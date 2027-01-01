# -*- coding: utf-8 -*-
"""Optional ffmpeg/ffplay integration. Everything degrades honestly if absent."""
import array, json, os, shutil, subprocess, sys, tempfile

from . import portable
APP_DIR = portable.app_dir()

_FIND_CACHE = {}
def _find(name):
    if name in _FIND_CACHE: return _FIND_CACHE[name]
    found = None
    for cand in (os.path.join(APP_DIR, "tools", name + ".exe"),
                 os.path.join(APP_DIR, "tools", name),
                 os.path.join(portable.root_dir(), "tools", name + ".exe"),
                 os.path.join(APP_DIR, name + ".exe")):
        if os.path.isfile(cand): found = cand; break
    if not found: found = shutil.which(name)
    _FIND_CACHE[name] = found
    return found

def ffmpeg(): return _find("ffmpeg")
def ffprobe(): return _find("ffprobe")
def ffplay(): return _find("ffplay")

def _run(cmd, timeout=120):
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **kw)

def probe_duration(path):
    """Fast duration: one tiny ffprobe query (csv, no stream analysis).
    Falls back to full format JSON, then ffmpeg banner. 0.0 if unknown."""
    fp = ffprobe()
    if fp:
        for cmd in ([fp, "-v", "quiet", "-probesize", "1M", "-analyzeduration", "0",
                     "-show_entries", "format=duration", "-of", "csv=p=0", path],
                    [fp, "-v", "quiet", "-print_format", "json", "-show_format", path]):
            try:
                r = _run(cmd, 15)
                out = r.stdout.decode("utf-8", "replace").strip()
                if out.startswith("{"):
                    return float(json.loads(out)["format"]["duration"])
                if out:
                    return float(out.splitlines()[0])
            except Exception:
                pass
    ff = ffmpeg()
    if ff:
        try:
            r = _run([ff, "-i", path], 15)
            import re
            m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
            if m: return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
    return 0.0

def extract_frame(video, at, width=480, fmt="jpg", accurate=False):
    """One frame as JPEG bytes (PNG if fmt="png"), or None.
    Keyframe-only decode first (much faster on 1080p/4K: no B-frame chain),
    accurate decode as fallback. Small width: preview never needs more."""
    ff = ffmpeg()
    if not ff: return None
    codec = "png" if fmt == "png" else "mjpeg"
    magic = b"\x89PNG" if fmt == "png" else b"\xff\xd8"
    for skip in (([],) if accurate else (["-skip_frame", "nokey"], [])):
        cmd = [ff, "-v", "error"] + skip + ["-ss", "%.3f" % at, "-i", video,
               "-an", "-sn", "-dn", "-frames:v", "1",
               "-vf", "scale=%d:-2,format=yuvj420p" % width, "-f", "image2pipe",
               "-vcodec", codec]
        if fmt != "png": cmd += ["-q:v", "6"]
        cmd.append("-")
        try:
            r = _run(cmd, 30)
            if r.returncode == 0 and r.stdout[:len(magic)] == magic:
                return r.stdout
        except Exception:
            pass
    return None

def filmstrip_plan(duration, cap=16):
    """Evenly spaced frame times, capped so old PCs never decode much:
    <=16 small frames whatever the length (30min -> one per ~2min)."""
    if not duration or duration <= 0:
        return []
    n = int(min(cap, max(4, duration / 1.5)))
    if duration < 8:
        n = max(4, int(duration))
    return [round(duration * (i + 0.5) / n, 3) for i in range(n)]

def extract_filmstrip(video, duration, width=128, cap=16):
    """[(time, jpeg_bytes)] keyframe-strip frames. Input-seek per frame
    (decodes only from the nearest keyframe), 160px JPEG q7, capped
    count, sequential in a background worker; caller caches the result
    so it runs once per video. No full decode, tiny RAM."""
    frames = []
    for t in filmstrip_plan(duration, cap):
        img = extract_frame(video, t, width)  # keyframe-first, accurate fallback
        if img:
            frames.append((t, img))
    return frames

def extract_pcm(video, rate=8000):
    """Mono 16-bit PCM samples for waveform/VAD, or None."""
    ff = ffmpeg()
    if not ff: return None
    try:
        r = _run([ff, "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", str(rate),
                  "-f", "s16le", "-"], 600)
        if r.returncode != 0: return None
        a = array.array("h"); a.frombytes(r.stdout[:len(r.stdout) // 2 * 2])
        return a
    except Exception:
        return None

def extract_peaks(video, duration=0.0, buckets=900, rate=4000):
    """Streaming waveform peaks: decode audio in chunks, keep only the
    per-bucket max. RAM stays ~KB even for a 3-hour video (extract_pcm
    held every sample + a stdout copy). Returns normalized peaks list."""
    ff = ffmpeg()
    if not ff: return []
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen([ff, "-v", "error", "-i", video, "-vn", "-ac", "1",
                                 "-ar", str(rate), "-f", "s16le", "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
    except Exception:
        return []
    # bucket width in samples; unknown duration -> 1 bucket/second, downsample later
    per = max(1, int(duration * rate / buckets)) if duration > 0 else rate
    peaks, cur_max, cur_n, leftover = [], 0, 0, b""
    try:
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk: break
            data = leftover + chunk
            if len(data) % 2: data, leftover = data[:-1], data[-1:]
            else: leftover = b""
            a = array.array("h"); a.frombytes(data)
            if sys.byteorder == "big": a.byteswap()
            i = 0
            while i < len(a):
                take = min(per - cur_n, len(a) - i)
                seg = a[i:i + take]
                m = max(max(seg), -min(seg)) if seg else 0
                if m > cur_max: cur_max = m
                cur_n += take; i += take
                if cur_n >= per:
                    peaks.append(cur_max / 32768.0); cur_max, cur_n = 0, 0
        proc.wait(timeout=30)
    except Exception:
        try: proc.kill()
        except Exception: pass
        return []
    if cur_n: peaks.append(cur_max / 32768.0)
    if len(peaks) > buckets:  # duration was unknown/wrong: fold down
        folded = []
        step = len(peaks) / float(buckets)
        for i in range(buckets):
            folded.append(max(peaks[int(i * step):max(int((i + 1) * step), int(i * step) + 1)]))
        peaks = folded
    top = max(peaks) if peaks else 0.0
    if 0.005 < top < 0.9:
        gain = min(8.0, 0.9 / top)
        peaks = [min(1.0, p * gain) for p in peaks]
    return peaks

def extract_wav16k(video, out_path, start=None, length=None):
    ff = ffmpeg()
    if not ff: return False
    cmd = [ff, "-y", "-v", "error"]
    if start is not None: cmd += ["-ss", "%.3f" % start]
    cmd += ["-i", video]
    if length is not None: cmd += ["-t", "%.3f" % length]
    cmd += ["-vn", "-ac", "1", "-ar", "16000", out_path]
    try:
        return _run(cmd, 900).returncode == 0 and os.path.isfile(out_path)
    except Exception:
        return False

def play_video(video, start=0.0):
    """Open ffplay window at position. Returns Popen or None."""
    fp = ffplay()
    if not fp: return None
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen([fp, "-ss", "%.3f" % start, "-autoexit",
                             "-window_title", "Frame Studio Native", video],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, **kw)

def export_cut_video(video, segments, out_path, lite=True, burn_srt=None, progress=None):
    """Join kept segments. Re-encode (accurate) lite 480p or 720p. Returns (ok, message)."""
    ff = ffmpeg()
    if not ff: return False, "ffmpeg not found"
    if not segments: return False, "no segments to keep"
    height = 480 if lite else 720
    parts = []
    for i, (a, b) in enumerate(segments):
        parts.append("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,scale=-2:%d[v%d];"
                     "[0:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS[a%d]"
                     % (a, b, height, i, a, b, i))
    concat_in = "".join("[v%d][a%d]" % (i, i) for i in range(len(segments)))
    graph = ";".join(parts) + ";" + concat_in + "concat=n=%d:v=1:a=1[v][a]" % len(segments)
    if burn_srt:
        esc = burn_srt.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        graph += ";[v]subtitles='%s'[vout]" % esc
        vmap = "[vout]"
    else:
        vmap = "[v]"
    cmd = [ff, "-y", "-i", video, "-filter_complex", graph, "-map", vmap, "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "26" if lite else "23",
           "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out_path]
    try:
        r = _run(cmd, 3600)
        if r.returncode == 0 and os.path.isfile(out_path): return True, "ok"
        return False, r.stderr.decode("utf-8", "replace")[-500:]
    except Exception as e:
        return False, str(e)


def tool_versions():
    return {n: _find(n) for n in ("ffmpeg", "ffprobe", "ffplay")}
