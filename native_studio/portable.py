# -*- coding: utf-8 -*-
"""Portable layout core (Phase 1): App/Data separation like PortableApps,
OBS/VS Code marker pattern (pre-shipped), Telegram read-only fallback.

Layout:  FrameStudio.exe / App/ (code+runtime+tools) / Data/ (all writes)
Dev/source layout (no App folder) still works: Data beside the code when
portable.txt exists, else the OS data folder.
Python 3.8+, zero dependencies. No telemetry, no registry, no downloads.
"""
import hashlib, json, os, shutil, subprocess, sys, time

VERSION = "1.4.6"
SCHEMA_VERSION = 2
_CODE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def root_dir(environ=None):
    """Portable root (folder holding FrameStudio.exe, App/, Data/)."""
    environ = os.environ if environ is None else environ
    env_root = environ.get("FRAME_STUDIO_ROOT")
    if env_root:
        return os.path.abspath(env_root)
    # Packaged: code lives in <root>/App, marker at <root>/portable.txt
    parent = os.path.dirname(_CODE_DIR)
    if os.path.basename(_CODE_DIR).lower() == "app" and (
            os.path.isfile(os.path.join(parent, "portable.txt")) or
            os.path.isdir(os.path.join(parent, "Data"))):
        return parent
    return _CODE_DIR


def app_dir():
    """Folder holding code/sample/tools (App/ packaged, repo root in dev)."""
    root = root_dir()
    cand = os.path.join(root, "App")
    if os.path.isdir(os.path.join(cand, "native_studio")):
        return cand
    return _CODE_DIR


def is_portable(argv=None):
    argv = sys.argv if argv is None else argv
    root = root_dir()
    return ("--portable" in argv or
            os.path.isfile(os.path.join(root, "portable.txt")) or
            os.path.isdir(os.path.join(root, "Data")))


def _writable(folder):
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
        probe = os.path.join(folder, ".write-test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


_STATE = {}


def data_dir(argv=None, environ=None):
    """All writes go here. Portable Data/ first; if the folder is
    read-only (Program Files, locked USB) fall back to
    %LOCALAPPDATA%\\FrameStudio and remember to tell the user in Arabic
    (never silently). Result cached per process."""
    if "data" in _STATE:
        return _STATE["data"]
    environ = os.environ if environ is None else environ
    fallback = False
    if is_portable(argv):
        cand = os.path.join(root_dir(environ), "Data")
        if _writable(cand):
            chosen = cand
        else:
            fallback = True
            base = (environ.get("LOCALAPPDATA") or environ.get("APPDATA")
                    or os.path.expanduser("~"))
            chosen = os.path.join(base, "FrameStudio")
            _writable(chosen)
    elif sys.platform.startswith("win"):
        base = environ.get("APPDATA") or os.path.expanduser("~")
        chosen = os.path.join(base, "FrameStudioNative")
    else:
        base = environ.get("XDG_DATA_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share")
        chosen = os.path.join(base, "frame-studio-native")
    for sub in ("cache", "logs", "tmp", "autosave", "models"):
        try:
            os.makedirs(os.path.join(chosen, sub), exist_ok=True)
        except Exception:
            pass
    _STATE["data"] = chosen
    _STATE["fallback"] = fallback
    return chosen


def data_fallback_used():
    data_dir()
    return bool(_STATE.get("fallback"))


def apply_env():
    """Redirect temp/Qt caches into Data/; no bytecode writes into App/."""
    d = data_dir()
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    tmp = os.path.join(d, "tmp")
    for var in ("TEMP", "TMP", "TMPDIR"):
        os.environ[var] = tmp
    os.environ.setdefault("QT_XDG_CACHE_HOME", os.path.join(d, "cache"))
    return d


# ---------------- path tokens / relink ----------------
def tokenize(path):
    """Store paths inside the portable tree as ${DATA}/... or ${APP}/...
    so moving the folder / changing drive letter keeps working."""
    if not path:
        return path
    ap = os.path.abspath(path)
    for token, base in (("${DATA}", data_dir()), ("${APP}", app_dir()),
                        ("${ROOT}", root_dir())):
        base = os.path.abspath(base)
        if ap == base or ap.startswith(base + os.sep):
            return token + ap[len(base):].replace(os.sep, "/")
    return path


def detokenize(path):
    if not path:
        return path
    for token, base in (("${DATA}", data_dir()), ("${APP}", app_dir()),
                        ("${ROOT}", root_dir())):
        if path.startswith(token):
            return os.path.join(base, path[len(token):].lstrip("/\\"))
    return path


def relink(path):
    """Resolve a stored path; if the drive letter changed, search the
    portable root + Data for the same filename (bounded)."""
    p = detokenize(path)
    if os.path.isfile(p):
        return p
    name = p.replace("\\", "/").rstrip("/").split("/")[-1]
    for base in (root_dir(), data_dir(), app_dir()):
        cand = os.path.join(base, name)
        if os.path.isfile(cand):
            return cand
    return p


# ---------------- atomic JSON with schema + .bak ----------------
def atomic_write_json(path, data):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    if os.path.isfile(path):
        try:
            shutil.copyfile(path, path + ".bak")
        except Exception:
            pass
    os.replace(tmp, path)
    return True


def read_json(path, default=None):
    for cand in (path, path + ".bak"):
        try:
            with open(cand, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            continue
    return default


# ---------------- cache prune / log rotation ----------------
def prune_cache(cache_dir, cap_bytes=200 * 1024 * 1024):
    """Oldest-first prune so the cache never eats a small USB stick."""
    try:
        entries = []
        total = 0
        for name in os.listdir(cache_dir):
            p = os.path.join(cache_dir, name)
            if os.path.isfile(p):
                st = os.stat(p)
                entries.append((st.st_mtime, st.st_size, p))
                total += st.st_size
        entries.sort()
        removed = 0
        for _mt, size, p in entries:
            if total <= cap_bytes:
                break
            try:
                os.remove(p)
                total -= size
                removed += 1
            except Exception:
                pass
        return removed
    except Exception:
        return 0


def rotate_logs(log_dir, keep=5, max_bytes=1024 * 1024):
    """errors.log + errors.log.1..4, each <=1MB."""
    base = os.path.join(log_dir, "errors.log")
    try:
        if not (os.path.isfile(base) and os.path.getsize(base) > max_bytes):
            return False
        for i in range(keep - 1, 0, -1):
            src = base if i == 1 else "%s.%d" % (base, i - 1)
            dst = "%s.%d" % (base, i)
            if os.path.isfile(src):
                os.replace(src, dst)
        return True
    except Exception:
        return False


# ---------------- self-check (cached, <300ms budget) ----------------
def _tool_version(path):
    try:
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run([path, "-version"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=10, **kw)
        first = r.stdout.decode("utf-8", "replace").splitlines()[0]
        return first.strip()[:120]
    except Exception:
        return ""


def self_check(tools):
    """tools: {name: path_or_None}. Returns dict with ok/problems/versions.
    Cached in Data/selfcheck.json keyed by tool mtimes+size."""
    d = data_dir()
    sig_parts = []
    for name in sorted(tools):
        p = tools[name]
        try:
            st = os.stat(p) if p else None
            sig_parts.append("%s:%s:%d:%d" % (name, p, st.st_size,
                                              int(st.st_mtime)) if st
                             else "%s:missing" % name)
        except Exception:
            sig_parts.append("%s:missing" % name)
    sig = hashlib.sha1("|".join(sig_parts).encode()).hexdigest()
    cache_path = os.path.join(d, "selfcheck.json")
    cached = read_json(cache_path)
    if cached and cached.get("sig") == sig:
        cached["cached"] = True
        return cached
    problems, versions = [], {}
    if data_fallback_used():
        problems.append("data-fallback")
    for name in ("ffmpeg", "ffplay"):  # ffprobe optional since 1.3.7
        p = tools.get(name)
        if not p or not os.path.isfile(p):
            problems.append("missing-" + name)
        else:
            v = _tool_version(p)
            versions[name] = v
            if not v:
                problems.append("broken-" + name)
    try:
        free = shutil.disk_usage(d).free
        if free < 200 * 1024 * 1024:
            problems.append("low-disk")
    except Exception:
        free = 0
    result = {"sig": sig, "ok": not problems, "problems": problems,
              "versions": versions, "free_bytes": free,
              "data_dir": d, "fallback": data_fallback_used(),
              "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "cached": False}
    try:
        atomic_write_json(cache_path, result)
    except Exception:
        pass
    return result


def check_update(timeout=8):
    """Check-only: ask GitHub for the latest release tag. Never downloads
    or replaces anything. Returns (tag_or_None, url). User-tap only."""
    import urllib.request
    url = "https://api.github.com/repos/saweaqabdallah/FrameStudio/releases/latest"
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "FrameStudio/%s" % VERSION,
                          "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("tag_name"), data.get(
            "html_url", "https://github.com/saweaqabdallah/FrameStudio/releases")
    except Exception:
        return None, "https://github.com/saweaqabdallah/FrameStudio/releases"
