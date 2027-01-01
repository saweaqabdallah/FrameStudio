# -*- coding: utf-8 -*-
"""Optional ffmpeg/ffplay integration. Everything degrades honestly if absent."""
import array, json, os, shutil, subprocess, sys, tempfile

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _find(name):
    for cand in (os.path.join(APP_DIR, "tools", name + ".exe"),
                 os.path.join(APP_DIR, "tools", name),
                 os.path.join(APP_DIR, name + ".exe")):
        if os.path.isfile(cand): return cand
    return shutil.which(name)

def ffmpeg(): return _find("ffmpeg")
def ffprobe(): return _find("ffprobe")
def ffplay(): return _find("ffplay")

def _run(cmd, timeout=120):
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **kw)

def probe_duration(path):
    fp = ffprobe()
    if fp:
        try:
            r = _run([fp, "-v", "quiet", "-print_format", "json", "-show_format", path], 30)
            return float(json.loads(r.stdout.decode("utf-8", "replace"))["format"]["duration"])
        except Exception:
            pass
    ff = ffmpeg()
    if ff:
        try:
            r = _run([ff, "-i", path], 30)
            import re
            m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
            if m: return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
    return 0.0

def extract_frame(video, at, width=480):
    """Return PNG bytes of one frame, or None."""
    ff = ffmpeg()
    if not ff: return None
    try:
        r = _run([ff, "-v", "error", "-ss", "%.3f" % at, "-i", video, "-frames:v", "1",
                  "-vf", "scale=%d:-2" % width, "-f", "image2pipe", "-vcodec", "png", "-"], 60)
        return r.stdout if r.returncode == 0 and r.stdout[:4] == b"\x89PNG" else None
    except Exception:
        return None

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
