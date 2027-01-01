# -*- coding: utf-8 -*-
"""Pure helpers: drop classification/pairing, settings/recent/cache, quality,
i18n, themes, error-report scrubbing. Python 3.8+, zero dependencies, offline.
Never stores or returns any API key; never logs cue text."""
import hashlib, json, os, re, sys, time
from . import core, portable

VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".mpg", ".mpeg",
              ".wmv", ".flv", ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")
SUB_EXTS = (".srt", ".vtt", ".ass", ".ssa", ".txt")
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------- drop / pairing ----------------
def classify_path(path):
    if os.path.isdir(path):
        return "folder"
    ext = os.path.splitext(path)[1].lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in SUB_EXTS:
        return "sub"
    return "other"

def _stem(path):
    return os.path.splitext(os.path.basename(path))[0].lower()

def scan_folder(folder, limit=200):
    """Find first video + best-matching subtitle in a folder (non-recursive
    first, then one level deep). Returns (video_or_None, sub_or_None)."""
    videos, subs = [], []
    try:
        names = sorted(os.listdir(folder)[:4000])
    except OSError:
        return None, None
    for name in names[:limit * 4]:
        p = os.path.join(folder, name)
        k = classify_path(p) if os.path.isfile(p) else "other"
        if k == "video":
            videos.append(p)
        elif k == "sub":
            subs.append(p)
    if not videos:  # one level deep, bounded: first 40 subfolders only
        for name in names[:40]:
            sub_dir = os.path.join(folder, name)
            if os.path.isdir(sub_dir):
                v, s = scan_folder_shallow(sub_dir)
                if v:
                    return v, s
        return None, (subs[0] if subs else None)
    return videos[0], pair_subtitle(videos[0], subs)

def scan_folder_shallow(folder):
    videos, subs = [], []
    try:
        for name in sorted(os.listdir(folder)[:1000]):
            p = os.path.join(folder, name)
            if not os.path.isfile(p):
                continue
            k = classify_path(p)
            if k == "video":
                videos.append(p)
            elif k == "sub":
                subs.append(p)
    except OSError:
        pass
    if not videos:
        return None, None
    return videos[0], pair_subtitle(videos[0], subs)

def pair_subtitle(video, subs, strict=False):
    """Pick subtitle whose stem matches video stem (exact, then prefix like
    movie.ar.srt / movie.en.srt), else the only sub, else None."""
    if not subs:
        return None
    vs = _stem(video)
    for s in subs:
        if _stem(s) == vs:
            return s
    for s in subs:
        if _stem(s).startswith(vs + ".") or _stem(s).startswith(vs + "_") or _stem(s).startswith(vs + "-"):
            return s
    if strict:
        return None
    for s in subs:  # prefer Arabic track when names don't match
        if ".ar" in _stem(s) or _stem(s).endswith("_ar"):
            return s
    return subs[0]

def plan_drop(paths):
    """Turn dropped paths into an action plan dict:
    {video, sub, unsupported:[...], extra_videos:[...]}"""
    videos, subs, unsupported = [], [], []
    for p in paths:
        if not p:
            continue
        k = classify_path(p)
        if k == "video":
            videos.append(p)
        elif k == "sub":
            subs.append(p)
        elif k == "folder":
            v, s = scan_folder(p)
            if v:
                videos.append(v)
            if s:
                subs.append(s)
            if not v and not s:
                unsupported.append(p)
        else:
            unsupported.append(p)
    video = videos[0] if videos else None
    sub = pair_subtitle(video, subs) if video else (subs[0] if subs else None)
    return {"video": video, "sub": sub, "unsupported": unsupported,
            "extra_videos": videos[1:]}

# ---------------- settings / portable / recent ----------------
def is_portable(argv=None, app_dir=None):
    return portable.is_portable(argv)

def data_dir(argv=None, app_dir=None, environ=None):
    """All writes: portable Data/ (read-only -> LOCALAPPDATA fallback)."""
    return portable.data_dir(argv, environ)

DEFAULT_SETTINGS = {
    "theme": "studio",       # studio (web look) | light | dark
    "lang": "ar",            # ar | en
    "font_scale": 1.0,       # 0.9 / 1.0 / 1.15 / 1.3
    "lite": False,
    "tour_seen": False,
    "recent": [],            # list of video paths, newest first
    "last_video": "",
    "window": [1180, 740],
}

class Settings(object):
    def __init__(self, directory=None):
        self.dir = directory or data_dir()
        self.path = os.path.join(self.dir, "settings.json")
        self.data = dict(DEFAULT_SETTINGS)
        self.load()
    def load(self):
        d = portable.read_json(self.path)
        if isinstance(d, dict):
            # preserve unknown keys (forward compat), migrate stepwise
            for k, v in d.items():
                self.data[k] = v
            if int(d.get("schema_version", 1)) < portable.SCHEMA_VERSION:
                self.data["schema_version"] = portable.SCHEMA_VERSION
                self.save()
        return self.data
    def save(self):
        try:
            self.data["schema_version"] = portable.SCHEMA_VERSION
            return portable.atomic_write_json(self.path, self.data)
        except Exception:
            return False
    def get(self, key, default=None):
        return self.data.get(key, default)
    def set(self, key, value, save=True):
        self.data[key] = value
        if save:
            self.save()
    def add_recent(self, path, keep=8):
        if not path:
            return
        stored = portable.tokenize(path)
        recent = [p for p in self.data.get("recent", [])
                  if portable.detokenize(p) != path]
        recent.insert(0, stored)
        self.data["recent"] = recent[:keep]
        self.data["last_video"] = stored
        self.save()
    def recent_existing(self):
        out = []
        for p in self.data.get("recent", []):
            r = portable.relink(p)
            if os.path.isfile(r):
                out.append(r)
        return out

# ---------------- cache (peaks / thumbnail) ----------------
def cache_key(path):
    """Hash of absolute path + size + mtime: changes when the file changes."""
    try:
        st = os.stat(path)
        sig = "%s|%d|%d" % (os.path.abspath(path), st.st_size, int(st.st_mtime))
    except OSError:
        sig = os.path.abspath(path)
    return hashlib.sha1(sig.encode("utf-8", "replace")).hexdigest()[:20]

class Cache(object):
    def __init__(self, directory=None):
        self.dir = os.path.join(directory or data_dir(), "cache")
        portable.prune_cache(self.dir)
    def _path(self, path, kind):
        return os.path.join(self.dir, cache_key(path) + "." + kind)
    def get_peaks(self, path):
        try:
            with open(self._path(path, "peaks.json"), "r", encoding="utf-8") as f:
                d = json.load(f)
            peaks = [float(x) for x in d.get("peaks", [])]
            return peaks, float(d.get("duration", 0.0))
        except Exception:
            return None
    def put_peaks(self, path, peaks, duration):
        try:
            if not os.path.isdir(self.dir):
                os.makedirs(self.dir)
            with open(self._path(path, "peaks.json"), "w", encoding="utf-8") as f:
                json.dump({"peaks": [round(float(p), 4) for p in peaks],
                           "duration": float(duration)}, f)
            return True
        except Exception:
            return False
    def get_thumb(self, path):
        for kind, magic in (("thumb.jpg", b"\xff\xd8"), ("thumb.png", b"\x89PNG")):
            try:
                with open(self._path(path, kind), "rb") as f:
                    data = f.read()
                if data[:len(magic)] == magic:
                    return data
            except Exception:
                pass
        return None
    def put_thumb(self, path, img):
        if not img:
            return False
        kind = "thumb.png" if img[:4] == b"\x89PNG" else "thumb.jpg"
        try:
            if not os.path.isdir(self.dir):
                os.makedirs(self.dir)
            with open(self._path(path, kind), "wb") as f:
                f.write(img)
            return True
        except Exception:
            return False
    def get_filmstrip(self, path):
        """[(time, jpeg_bytes)] from Data/cache, or None."""
        try:
            import base64
            with open(self._path(path, "film.json"), "r", encoding="utf-8") as f:
                d = json.load(f)
            frames = [(float(t), base64.b64decode(b)) for t, b in d.get("frames", [])]
            frames = [(t, b) for t, b in frames if b[:2] == b"\xff\xd8"]
            return frames or None
        except Exception:
            return None
    def put_filmstrip(self, path, frames):
        if not frames:
            return False
        try:
            import base64
            if not os.path.isdir(self.dir):
                os.makedirs(self.dir)
            with open(self._path(path, "film.json"), "w", encoding="utf-8") as f:
                json.dump({"frames": [[t, base64.b64encode(b).decode("ascii")]
                                      for t, b in frames]}, f)
            return True
        except Exception:
            return False
    def get_duration(self, path):
        """Cached duration (path+size+mtime key): reopening is instant,
        no ffprobe process at all."""
        try:
            with open(self._path(path, "meta.json"), "r", encoding="utf-8") as f:
                return float(json.load(f).get("duration", 0.0)) or None
        except Exception:
            return None
    def put_duration(self, path, duration):
        if not duration:
            return False
        try:
            if not os.path.isdir(self.dir):
                os.makedirs(self.dir)
            with open(self._path(path, "meta.json"), "w", encoding="utf-8") as f:
                json.dump({"duration": float(duration)}, f)
            return True
        except Exception:
            return False

# ---------------- subtitle quality ----------------
def quality_report(cues):
    """Score 0-100 + counts. Reading speed = chars/sec (CPS); >21 too fast,
    line >42 chars long, overlaps, too-short <0.8s, empty."""
    cues = core.sort_cues(cues)
    issues = {"overlap": 0, "long_line": 0, "fast": 0, "short": 0, "empty": 0}
    if not cues:
        return {"score": 0, "issues": issues, "total": 0}
    bad = set()
    for i, c in enumerate(cues):
        dur = max(0.001, c.end - c.start)
        text = c.text.strip()
        if not text:
            issues["empty"] += 1; bad.add(i); continue
        if any(len(line) > 42 for line in text.split("\n")):
            issues["long_line"] += 1; bad.add(i)
        if len(text.replace("\n", " ")) / dur > 21.0:
            issues["fast"] += 1; bad.add(i)
        if dur < 0.8:
            issues["short"] += 1; bad.add(i)
        if i + 1 < len(cues) and cues[i + 1].start < c.end - 0.001:
            issues["overlap"] += 1; bad.add(i)
    score = int(round(100.0 * (1.0 - len(bad) / float(len(cues)))))
    return {"score": max(0, min(100, score)), "issues": issues, "total": len(cues)}

def fix_all(cues):
    """One-click fixes: drop empties, wrap long lines, extend short/fast cues
    into following gap, remove overlaps. Text words never change.
    Returns (new_cues, changed_count)."""
    src = [c.copy() for c in core.sort_cues(cues) if c.text.strip()]
    changed = len(cues) - len(src)
    out = []
    for i, c in enumerate(src):
        orig = (c.start, c.end, c.text)
        wrapped = []
        for line in c.text.split("\n"):
            line = line.strip()
            while len(line) > 42:  # hard-wrap even one very long word
                cut = line.rfind(" ", 0, 43)
                if cut < 20: cut = 42
                wrapped.append(line[:cut].strip()); line = line[cut:].strip()
            if line: wrapped.append(line)
        c.text = "\n".join(wrapped)
        # needed duration: at least 0.8s and readable at <=20 cps
        need = max(0.8, len(c.text.replace("\n", " ")) / 20.0)
        nxt = src[i + 1].start if i + 1 < len(src) else None
        if c.end - c.start < need:
            room = (nxt - 0.04) if nxt is not None else c.start + need
            c.end = max(c.end, min(c.start + need, room)) if room > c.end else c.end
        if out and c.start < out[-1].end:
            c.start = out[-1].end
            if c.end - c.start < 0.4:
                c.end = c.start + 0.4
        if (c.start, c.end, c.text) != orig:
            changed += 1
        out.append(c)
    return out, changed

# ---------------- error log / copy-report (scrubbed) ----------------
_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z_\-]{10,}|sk-[0-9A-Za-z_\-]{10,}|"
                        r"(?i:(api[_-]?key|token|secret|password)\s*[:=]\s*\S+))")
def scrub(text):
    return _SECRET_RE.sub("[hidden]", str(text))

def log_error(directory, message):
    try:
        log_dir = os.path.join(directory, "logs")
        if not os.path.isdir(log_dir):
            os.makedirs(log_dir)
        portable.rotate_logs(log_dir)
        path = os.path.join(log_dir, "errors.log")
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), scrub(message)[:500]))
        return path
    except Exception:
        return None

def error_report(directory, app_version, extra=None):
    """Copyable report: version/platform/settings flags + last log lines.
    Contains NO key, NO cue text, NO file contents."""
    lines = ["Frame Studio Native %s" % app_version,
             "platform: %s" % sys.platform,
             "python: %s" % sys.version.split()[0]]
    if extra:
        for k in sorted(extra):
            lines.append("%s: %s" % (k, scrub(extra[k])))
    try:
        with open(os.path.join(directory, "logs", "errors.log"), "r", encoding="utf-8",
                  errors="replace") as f:
            tail = f.read().splitlines()[-15:]
        if tail:
            lines.append("--- last errors ---")
            lines.extend(scrub(t) for t in tail)
    except Exception:
        lines.append("(no error log)")
    return "\n".join(lines)

# ---------------- i18n (main labels) + themes ----------------
STRINGS = {
    "ar": {"title": "استوديو الترجمة", "step1": "١ افتح فيديو", "step2": "٢ اسمع واكتب",
           "step3": "٣ صدّر", "open_video": "افتح فيديو", "listen": "اسمع واكتب الترجمة",
           "export": "صدّر الترجمة", "more": "أدوات أكثر ▾", "undo": "تراجع",
           "offline": "يشتغل من غير نت", "play": "▶ شغّل", "pause": "وقف",
           "new_cue": "سطر جديد", "delete_cue": "احذف السطر",
           "drop_hint": "سيب الفيديو هنا", "try_sample": "جرّب بمثال",
           "recent": "آخر فيديوهات", "help": "مساعدة", "tour": "جولة تعريفية",
           "empty_cues": "لسه مفيش ترجمة — دوس «اسمع واكتب» وأنا أكتبها لك",
           "empty_home": "اسحب فيديو وسيبه هنا، أو دوس «افتح فيديو»",
           "cues": "الترجمة", "ready": "جاهز"},
    "en": {"title": "Frame Studio", "step1": "1 Open video", "step2": "2 Listen & write",
           "step3": "3 Export", "open_video": "Open video", "listen": "Listen & write subtitles",
           "export": "Export subtitles", "more": "More tools ▾", "undo": "Undo",
           "offline": "Works offline", "play": "▶ Play", "pause": "Stop",
           "new_cue": "New cue", "delete_cue": "Delete cue",
           "drop_hint": "Drop the video here", "try_sample": "Try a sample",
           "recent": "Recent videos", "help": "Help", "tour": "Guided tour",
           "empty_cues": "No subtitles yet — press Listen & write",
           "empty_home": "Drag a video here, or press Open video",
           "cues": "Subtitles", "ready": "Ready"},
}
def tr(lang, key):
    return STRINGS.get(lang, STRINGS["ar"]).get(key, STRINGS["ar"].get(key, key))

# "studio" = the modern web-version look (frame-studio/webui/style.css
# tokens): deep navy, violet primary, cyan accent, panel cards.
THEMES = {
    "studio": {"bg": "#0E1016", "surface": "#191D2B", "panel2": "#1F2436",
               "ink": "#EEF0F8", "muted": "#A6ABC4", "faint": "#767D9C",
               "primary": "#8B7CF6", "primary_dark": "#6A5AE0",
               "primary_ink": "#B7AAFF", "accent2": "#38C8D8",
               "accent2_dark": "#2A9DB5", "amber": "#F5B84C",
               "cue_hi": "#262046", "chip": "#241D4D", "dim": "#141722",
               "border": "#2B3049", "video": "#05060A", "danger": "#F26D6D",
               "good": "#3ECF8E"},
    "light": {"bg": "#F7F3EC", "surface": "#FFFFFF", "panel2": "#FFFFFF",
              "ink": "#1F2430", "muted": "#5A6272", "faint": "#5A6272",
              "primary": "#0E7C66", "primary_dark": "#0A5F4E",
              "primary_ink": "#0A5F4E", "accent2": "#0E7C66",
              "accent2_dark": "#0A5F4E", "amber": "#E8A33D",
              "cue_hi": "#FFF3D6", "chip": "#E6F4EF", "dim": "#E9E4D8",
              "border": "#D8D2C4", "video": "#14161F", "danger": "#B3261E",
              "good": "#1B7A43"},
    "dark": {"bg": "#171A21", "surface": "#22262F", "panel2": "#22262F",
             "ink": "#F2EFE7", "muted": "#B8BDC9", "faint": "#B8BDC9",
             "primary": "#1FA98A", "primary_dark": "#178A6F",
             "primary_ink": "#7FD8C2", "accent2": "#1FA98A",
             "accent2_dark": "#178A6F", "amber": "#E8A33D",
             "cue_hi": "#4A3A17", "chip": "#173D34", "dim": "#2E333E",
             "border": "#3A404D", "video": "#0B0D13", "danger": "#FF8A80",
             "good": "#3ECF8E"},
}

def arabic_digits(n):
    return str(n).translate(dict((ord(str(i)), "٠١٢٣٤٥٦٧٨٩"[i]) for i in range(10)))


def batch_plan(folder):
    """Queue for a whole folder: [(video, paired_sub_or_None), ...] sorted."""
    videos, subs = [], []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        kind = classify_path(path)
        if kind == "video":
            videos.append(path)
        elif kind == "sub":
            subs.append(path)
    return [(v, pair_subtitle(v, subs, strict=True)) for v in videos]
