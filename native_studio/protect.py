# -*- coding: utf-8 -*-
"""Protection layers: nothing the user made is lost to a crash, a full
disk, a corrupt file, or a hung tool.

Python 3.8+, stdlib only. Error codes returned here match errors.py's
catalog, so the UI can hand any result straight to errors.entry_for().

Layers:
  1. atomic_write_text/json  - temp file in same dir + fsync + os.replace,
                               with .bak1..bak3 rotation of the previous
                               good copy BEFORE the replace.
  2. safe_load_json          - main -> bak1 -> bak2 -> bak3 -> default.
  3. check_disk_space/ram    - refuse early with a named code, not mid-write.
  4. run_guarded             - subprocess with timeout + process-tree kill.
  5. validate_video_input / sniff_file / check_media_magic
                             - extension, size, and magic bytes, so a
                               renamed/corrupt file is named exactly.
  6. install_crash_guard     - sys/threading excepthook -> scrubbed log +
                               recovery note; previous hook still runs.
  7. write/read/clear_recovery + detect_stale_recovery (autosave).
"""
import copy
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

try:
    from . import errors as _errors
except Exception:  # pragma: no cover - direct-script use
    _errors = None

VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".mpg",
              ".mpeg", ".wmv", ".flv")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")
MEDIA_EXTS = VIDEO_EXTS + AUDIO_EXTS
DEFAULT_MAX_MEDIA_BYTES = 8 * 1024 * 1024 * 1024  # 8 GiB sanity ceiling


def _scrub(text):
    return _errors.scrub(text) if _errors else str(text)


# ---------------- 1. atomic write + backup rotation ----------------
def backup_paths(path, count=3):
    return ["%s.bak%d" % (path, i) for i in range(1, count + 1)]


def _rotate_backups(path, count):
    """Current file -> .bak1, shifting older ones; .bak<count> drops off.
    Copy (not move): the original stays intact until os.replace lands."""
    if count <= 0 or not os.path.isfile(path):
        return
    for i in range(count, 1, -1):
        src, dst = "%s.bak%d" % (path, i - 1), "%s.bak%d" % (path, i)
        if os.path.isfile(src):
            try:
                os.replace(src, dst)
            except OSError:
                pass
    try:
        shutil.copyfile(path, path + ".bak1")
    except OSError:
        pass  # a failed backup must not block the save itself


def atomic_write_text(path, text, encoding="utf-8", backups=3, fsync=True):
    """Write text so a crash/power-cut mid-write can never leave a
    half-written file: temp in the same directory, flush+fsync, rotate
    backups, then atomic os.replace. Returns path. Raises OSError with
    the original file untouched on failure."""
    path = os.path.abspath(str(path))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder or ".",
                               prefix=".fs-tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
            fh.flush()
            if fsync:
                os.fsync(fh.fileno())
        _rotate_backups(path, backups)
        os.replace(tmp, path)
        tmp = None
        if fsync and os.name != "nt":  # persist the rename itself
            try:
                dfd = os.open(folder or ".", os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                pass
        return path
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def atomic_write_json(path, data, backups=3, indent=2):
    text = json.dumps(data, ensure_ascii=False, indent=indent)
    return atomic_write_text(path, text + "\n", backups=backups)


# ---------------- 2. safe load with backup recovery ----------------
def safe_load_json(path, default=None, backups=3, strict=False):
    """(data, recovered_from) where recovered_from is None when the main
    file was fine, else 'bak1'/'bak2'/'bak3'/'default'. A corrupt main
    file (crash mid-write in an older version, disk glitch) falls back
    to the newest readable backup instead of losing the project.
    strict=True re-raises instead of returning default."""
    candidates = [(str(path), None)] + [
        (p, "bak%d" % (i + 1)) for i, p in enumerate(backup_paths(path, backups))]
    last_exc = None
    for candidate, label in candidates:
        try:
            with open(candidate, "r", encoding="utf-8") as fh:
                return json.load(fh), label
        except FileNotFoundError as exc:
            last_exc = last_exc or exc
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            last_exc = exc
    if strict and last_exc is not None:
        raise last_exc
    return copy.deepcopy(default), "default"


def load_json_or_default(path, default=None, backups=3):
    return safe_load_json(path, default=default, backups=backups)[0]


# ---------------- 3. disk / RAM checks ----------------
def _existing_ancestor(path):
    p = os.path.abspath(str(path))
    while not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def disk_space(path):
    """{'total','used','free'} bytes for the volume holding path
    (nearest existing ancestor), or None if it cannot be measured."""
    try:
        usage = shutil.disk_usage(_existing_ancestor(path))
        return {"total": usage.total, "used": usage.used, "free": usage.free}
    except OSError:
        return None


def check_disk_space(path, needed_bytes=0, margin_bytes=64 * 1024 * 1024):
    """{'ok','code','free','needed'} - check BEFORE a big export/write so
    the failure is 'disk-full' up front, not a truncated file after.
    Unknown measurement -> ok True with code 'unknown' (never block on a
    measurement we could not make)."""
    needed = int(needed_bytes) + int(margin_bytes)
    space = disk_space(path)
    if space is None:
        return {"ok": True, "code": "unknown", "free": None, "needed": needed}
    ok = space["free"] >= needed
    return {"ok": ok, "code": "ok" if ok else "disk-full",
            "free": space["free"], "needed": needed}


def ram_info():
    """{'total','available'} bytes, values None when unmeasurable.
    Windows: GlobalMemoryStatusEx via ctypes. Linux: /proc/meminfo."""
    info = {"total": None, "available": None}
    if os.name == "nt":
        try:
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _MemStatus()
            status.dwLength = ctypes.sizeof(_MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(
                    ctypes.byref(status)):
                info["total"] = int(status.ullTotalPhys)
                info["available"] = int(status.ullAvailPhys)
        except Exception:
            pass
        return info
    try:
        with open("/proc/meminfo", "r") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    info["total"] = int(line.split()[1]) * 1024
                elif line.startswith("MemAvailable:"):
                    info["available"] = int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return info


def check_ram(min_available_bytes=256 * 1024 * 1024):
    """{'ok','code','available','needed'}; ok is None when RAM cannot be
    measured (caller decides), False/'memory' when clearly too low."""
    available = ram_info()["available"]
    if available is None:
        return {"ok": None, "code": "unknown", "available": None,
                "needed": int(min_available_bytes)}
    ok = available >= int(min_available_bytes)
    return {"ok": ok, "code": "ok" if ok else "memory",
            "available": available, "needed": int(min_available_bytes)}


# ---------------- 4. guarded subprocess ----------------
def _kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def run_guarded(cmd, timeout=120, cwd=None, env=None):
    """Run cmd (list, never shell) with a hard timeout and process-tree
    kill, so a hung ffmpeg/whisper cannot wedge the app or leave orphan
    children eating the old PC. Returns dict: returncode (None on
    timeout), stdout, stderr (text, errors replaced), timed_out,
    duration, code ('ok'/'timeout'/'tool-missing'/'tool-failed')."""
    if not cmd or isinstance(cmd, str):
        raise ValueError("cmd must be a non-empty list")
    kwargs = {"cwd": cwd, "env": env, "stdout": subprocess.PIPE,
              "stderr": subprocess.PIPE}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess,
                                          "CREATE_NEW_PROCESS_GROUP", 0)
        # No console flash on the old Windows target.
        kwargs["creationflags"] |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    started = time.time()
    try:
        proc = subprocess.Popen([str(c) for c in cmd], **kwargs)
    except FileNotFoundError:
        return {"returncode": None, "stdout": "", "stderr": "",
                "timed_out": False, "duration": time.time() - started,
                "code": "tool-missing"}
    except OSError as exc:
        code = "file-permission" if exc.errno in (errno.EACCES,
                                                  errno.EPERM) else "tool-failed"
        return {"returncode": None, "stdout": "", "stderr": _scrub(exc),
                "timed_out": False, "duration": time.time() - started,
                "code": code}
    try:
        out, err = proc.communicate(timeout=timeout)
        return {"returncode": proc.returncode,
                "stdout": out.decode("utf-8", "replace"),
                "stderr": err.decode("utf-8", "replace"),
                "timed_out": False, "duration": time.time() - started,
                "code": "ok" if proc.returncode == 0 else "tool-failed"}
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except Exception:
            out, err = b"", b""
        return {"returncode": None,
                "stdout": out.decode("utf-8", "replace"),
                "stderr": err.decode("utf-8", "replace"),
                "timed_out": True, "duration": time.time() - started,
                "code": "timeout"}


# ---------------- 5. input validation + magic sniff ----------------
def validate_video_input(path, max_bytes=DEFAULT_MAX_MEDIA_BYTES,
                         allowed_exts=MEDIA_EXTS):
    """{'ok','code','size','ext'} with exact codes: file-not-found,
    path-is-folder, empty-file, unsupported-format, too-big,
    file-permission, ok. Checks metadata only; pair with
    check_media_magic() for content."""
    ext = os.path.splitext(str(path))[1].lower()
    result = {"ok": False, "code": "unknown", "size": None, "ext": ext}
    if not os.path.exists(path):
        result["code"] = "file-not-found"
        return result
    if os.path.isdir(path):
        result["code"] = "path-is-folder"
        return result
    if ext not in allowed_exts:
        result["code"] = "unsupported-format"
        return result
    try:
        result["size"] = os.path.getsize(path)
    except OSError:
        result["code"] = "file-permission"
        return result
    if result["size"] == 0:
        result["code"] = "empty-file"
        return result
    if max_bytes and result["size"] > max_bytes:
        result["code"] = "too-big"
        return result
    if not os.access(path, os.R_OK):
        result["code"] = "file-permission"
        return result
    result.update(ok=True, code="ok")
    return result


def sniff_file(path, read_bytes=64):
    """Identify a file by magic bytes, not its name.
    {'kind','size'} kind in mp4/mov/m4a (ftyp brand), mkv-webm (EBML),
    avi/wav (RIFF), mp3, flac, ogg, aac, flv, wmv, mpg, zip, text,
    empty, unknown, unreadable."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(read_bytes)
    except OSError:
        return {"kind": "unreadable", "size": None}
    if size == 0 or not head:
        return {"kind": "empty", "size": size}
    kind = "unknown"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12].decode("ascii", "replace").strip().lower()
        kind = {"qt": "mov", "m4a": "m4a", "m4v": "mp4"}.get(brand, "mp4")
    elif head[:4] == b"\x1a\x45\xdf\xa3":
        kind = "mkv-webm"
    elif head[:4] == b"RIFF" and len(head) >= 12:
        kind = {"AVI ": "avi", "WAVE": "wav"}.get(
            head[8:12].decode("ascii", "replace"), "unknown")
    elif head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3",
                                            b"\xff\xf2"):
        kind = "mp3"
    elif head[:4] == b"fLaC":
        kind = "flac"
    elif head[:4] == b"OggS":
        kind = "ogg"
    elif head[:3] == b"FLV":
        kind = "flv"
    elif head[:4] == b"\x30\x26\xb2\x75":  # ASF header GUID start
        kind = "wmv"
    elif head[:4] == b"\x00\x00\x01\xba":
        kind = "mpg"
    elif head[:2] == b"\xff\xf1" or head[:2] == b"\xff\xf9":
        kind = "aac"
    elif head[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        kind = "zip"
    else:
        try:
            head.decode("utf-8")
            if b"\x00" not in head:
                kind = "text"
        except UnicodeDecodeError:
            pass
    return {"kind": kind, "size": size}


_EXT_KINDS = {
    ".mp4": ("mp4",), ".m4v": ("mp4",), ".mov": ("mov", "mp4"),
    ".m4a": ("m4a", "mp4"), ".mkv": ("mkv-webm",), ".webm": ("mkv-webm",),
    ".avi": ("avi",), ".wav": ("wav",), ".mp3": ("mp3",),
    ".flac": ("flac",), ".ogg": ("ogg",), ".flv": ("flv",),
    ".wmv": ("wmv",), ".mpg": ("mpg",), ".mpeg": ("mpg",),
    ".aac": ("aac", "mp3"),
}


def check_media_magic(path):
    """Does the content match the extension? {'ok','code','kind','ext'}.
    A text/zip file renamed .mp4 is 'corrupt-media' exactly, before
    ffmpeg ever sees it. Unknown magic is NOT condemned (some valid
    variants sniff unknown) - it returns ok with code 'unknown-magic'
    so the caller can let ffmpeg be the judge."""
    ext = os.path.splitext(str(path))[1].lower()
    sniff = sniff_file(path)
    kind = sniff["kind"]
    base = {"ok": False, "code": "unknown", "kind": kind, "ext": ext}
    if kind == "empty":
        base["code"] = "empty-file"
        return base
    if kind == "unreadable":
        base["code"] = "file-permission"
        return base
    expected = _EXT_KINDS.get(ext)
    if expected is None:
        base.update(ok=True, code="unknown-magic")
        return base
    if kind in expected:
        base.update(ok=True, code="ok")
        return base
    if kind == "unknown":
        base.update(ok=True, code="unknown-magic")
        return base
    base["code"] = "corrupt-media"  # known content, wrong container
    return base


# ---------------- 6. global crash guard ----------------
def install_crash_guard(log_path, recovery_note_path=None, on_crash=None):
    """Install sys + threading excepthooks: append a scrubbed traceback
    to log_path, drop a JSON recovery note (so next launch can say
    'recovered after a crash' and offer the autosave), call on_crash
    (best-effort), then delegate to the previous hook. KeyboardInterrupt
    is not a crash. Returns an uninstall() callable."""
    prev_sys = sys.excepthook
    prev_thread = getattr(threading, "excepthook", None)
    state = {"installed": True}

    def _record(exc_type, exc, tb):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S %z")
        try:
            import traceback
            text = "".join(traceback.format_exception(exc_type, exc, tb))
            folder = os.path.dirname(os.path.abspath(str(log_path)))
            os.makedirs(folder, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write("\n=== crash %s ===\n%s\n" % (stamp, _scrub(text)))
        except Exception:
            pass
        if recovery_note_path:
            try:
                atomic_write_json(recovery_note_path, {
                    "crashed_at": stamp, "epoch": time.time(),
                    "type": getattr(exc_type, "__name__", str(exc_type)),
                    "message": _scrub(exc)[:500],
                    "log": os.path.basename(str(log_path)),
                }, backups=0)
            except Exception:
                pass
        if on_crash:
            try:
                on_crash(exc_type, exc, tb)
            except Exception:
                pass

    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            prev_sys(exc_type, exc, tb)
            return
        _record(exc_type, exc, tb)
        prev_sys(exc_type, exc, tb)

    def _thread_hook(args):
        if issubclass(args.exc_type, KeyboardInterrupt):
            return
        _record(args.exc_type, args.exc_value, args.exc_traceback)
        if prev_thread:
            prev_thread(args)

    sys.excepthook = _hook
    if prev_thread is not None:
        threading.excepthook = _thread_hook

    def uninstall():
        if state["installed"]:
            state["installed"] = False
            if sys.excepthook is _hook:
                sys.excepthook = prev_sys
            if prev_thread is not None and threading.excepthook is _thread_hook:
                threading.excepthook = prev_thread

    return uninstall


# ---------------- 7. autosave / recovery ----------------
def write_recovery(path, data):
    """Autosave snapshot with a timestamp, written atomically. `data`
    must be a dict; '_saved_at'/'_pid' are added (not mutating caller's)."""
    payload = dict(data)
    payload["_saved_at"] = time.time()
    payload["_pid"] = os.getpid()
    return atomic_write_json(path, payload, backups=1)


def read_recovery(path, max_age_seconds=None):
    """(data_or_None, stale). data is None when missing/corrupt (backup
    is tried). stale=True when older than max_age_seconds, or when the
    timestamp is missing/unreadable - a recovery file of unknown age is
    never silently trusted as fresh."""
    data, _src = safe_load_json(path, default=None, backups=1)
    if not isinstance(data, dict):
        return None, True
    saved_at = data.get("_saved_at")
    if not isinstance(saved_at, (int, float)):
        return data, True
    if max_age_seconds is not None and time.time() - saved_at > max_age_seconds:
        return data, True
    return data, False


def detect_stale_recovery(path, max_age_seconds=24 * 3600):
    """{'exists','stale','age_seconds','saved_at'} for the launch check:
    exists + not stale -> offer restore; stale -> offer discard."""
    data, stale = read_recovery(path, max_age_seconds=max_age_seconds)
    if data is None:
        return {"exists": False, "stale": True, "age_seconds": None,
                "saved_at": None}
    saved_at = data.get("_saved_at")
    age = (time.time() - saved_at
           if isinstance(saved_at, (int, float)) else None)
    return {"exists": True, "stale": stale, "age_seconds": age,
            "saved_at": saved_at}


def clear_recovery(path):
    """Remove recovery file + its backup (clean exit / user discarded).
    Returns True if anything was removed."""
    removed = False
    for candidate in [str(path)] + backup_paths(path, 1):
        try:
            os.remove(candidate)
            removed = True
        except OSError:
            pass
    return removed
