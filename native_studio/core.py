# -*- coding: utf-8 -*-
"""Frame Studio Native - subtitle core. Pure Python 3.8+, zero dependencies, offline."""
import json, re

class Cue(object):
    __slots__ = ("start", "end", "text")
    def __init__(self, start, end, text):
        self.start = float(start); self.end = float(end); self.text = text or ""
    def copy(self): return Cue(self.start, self.end, self.text)
    def to_dict(self): return {"start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}
    @staticmethod
    def from_dict(d): return Cue(d.get("start", 0), d.get("end", 0), d.get("text", ""))
    def __repr__(self): return "Cue(%.3f,%.3f,%r)" % (self.start, self.end, self.text)

def parse_time(s):
    s = s.strip().replace(",", ".")
    parts = s.split(":")
    try:
        if len(parts) == 3: return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2: return int(parts[0]) * 60 + float(parts[1])
        return float(s)
    except ValueError:
        return 0.0

def fmt_time(t, sep=","):
    t = max(0.0, float(t)); ms = int(round((t - int(t)) * 1000)); s = int(t)
    if ms == 1000: s += 1; ms = 0
    return "%02d:%02d:%02d%s%03d" % (s // 3600, (s % 3600) // 60, s % 60, sep, ms)

def fmt_clock(t):
    t = max(0.0, float(t)); s = int(t)
    return "%02d:%02d:%02d.%d" % (s // 3600, (s % 3600) // 60, s % 60, int((t - s) * 10))

_TAG = re.compile(r"<[^>]+>|\{\\[^}]*\}")
def clean_text(t):
    return _TAG.sub("", t or "").replace("\r", "").strip()

def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = [l for l in block.split("\n") if l.strip()]
        if not lines: continue
        idx = 0
        if "-->" not in lines[0] and len(lines) > 1: idx = 1
        if idx >= len(lines) or "-->" not in lines[idx]: continue
        a, b = lines[idx].split("-->", 1)
        cues.append(Cue(parse_time(a), parse_time(b.split()[0]), clean_text("\n".join(lines[idx+1:]))))
    return sort_cues(cues)

def parse_vtt(text):
    cues = []
    body = text.replace("\r\n", "\n")
    for block in re.split(r"\n\s*\n", body):
        lines = [l for l in block.split("\n") if l.strip()]
        ti = [i for i, l in enumerate(lines) if "-->" in l]
        if not ti: continue
        i = ti[0]; a, b = lines[i].split("-->", 1)
        cues.append(Cue(parse_time(a), parse_time(b.split()[0]), clean_text("\n".join(lines[i+1:]))))
    return sort_cues(cues)

def parse_ass(text):
    cues = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.lower().startswith("dialogue:"): continue
        parts = line.split(",", 9)
        if len(parts) < 10: continue
        cues.append(Cue(parse_time(parts[1]), parse_time(parts[2]),
                        clean_text(parts[9].replace("\\N", "\n").replace("\\n", "\n"))))
    return sort_cues(cues)

def parse_txt(text):
    cues = []; t = 0.0
    for line in text.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line: continue
        cues.append(Cue(t, t + 2.5, line)); t += 3.0
    return cues

def parse_subtitles(text, filename=""):
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "vtt" or text.lstrip().startswith("WEBVTT"): return parse_vtt(text)
    if ext in ("ass", "ssa") or "[Events]" in text: return parse_ass(text)
    if ext == "txt": return parse_txt(text)
    return parse_srt(text)

def sort_cues(cues):
    return sorted([c for c in cues if c.text.strip() or c.end > c.start], key=lambda c: (c.start, c.end))

def to_srt(cues):
    out = []
    for i, c in enumerate(sort_cues(cues), 1):
        out.append("%d\n%s --> %s\n%s\n" % (i, fmt_time(c.start), fmt_time(c.end), c.text.strip()))
    return "\n".join(out)

def to_vtt(cues):
    out = ["WEBVTT\n"]
    for c in sort_cues(cues):
        out.append("%s --> %s\n%s\n" % (fmt_time(c.start, "."), fmt_time(c.end, "."), c.text.strip()))
    return "\n".join(out)

def to_ass(cues):
    head = ("[Script Info]\nTitle: Frame Studio Native\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
            "Alignment, MarginL, MarginR, MarginV, Outline, Shadow\n"
            "Style: Default,Arial,28,&H00FFFFFF,&H00000000,&H64000000,0,2,20,20,30,2,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    def at(t):
        s = fmt_time(t, "."); return s[1:] if s.startswith("0") else s
    lines = [head]
    for c in sort_cues(cues):
        lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (at(c.start), at(c.end),
                     c.text.strip().replace("\n", "\\N")))
    return "\n".join(lines) + "\n"

def to_txt(cues):
    return "\n".join(c.text.strip().replace("\n", " ") for c in sort_cues(cues)) + "\n"

def export_subtitles(cues, fmt):
    return {"srt": to_srt, "vtt": to_vtt, "ass": to_ass, "txt": to_txt}[fmt](cues)

# ---- editing operations (pure, testable) ----
def split_cue(cue, at=None):
    at = cue.start + (cue.end - cue.start) / 2.0 if at is None else min(max(at, cue.start + 0.1), cue.end - 0.1)
    words = cue.text.split()
    if len(words) > 1:
        frac = (at - cue.start) / max(0.001, cue.end - cue.start)
        k = min(len(words) - 1, max(1, int(round(len(words) * frac))))
        t1, t2 = " ".join(words[:k]), " ".join(words[k:])
    else:
        t1 = t2 = cue.text
    return Cue(cue.start, at, t1), Cue(at, cue.end, t2)

def merge_cues(a, b):
    return Cue(min(a.start, b.start), max(a.end, b.end),
               (a.text.strip() + " " + b.text.strip()).strip())

def organize_cues(cues, max_chars=84, min_dur=0.8, max_dur=7.0):
    """Split long cues, fix durations/overlaps. Used after transcription."""
    out = []
    for c in sort_cues(cues):
        text = " ".join(c.text.split())
        if not text: continue
        pieces = []
        while len(text) > max_chars:
            cut = max(text.rfind(p, 0, max_chars) for p in ("،", ",", ".", "؟", "?", "!", "؛", ";"))
            if cut < max_chars * 0.4: cut = text.rfind(" ", 0, max_chars)
            if cut <= 0: cut = max_chars
            pieces.append(text[:cut + 1].strip()); text = text[cut + 1:].strip()
        pieces.append(text)
        total = max(0.001, c.end - c.start); pos = c.start
        weights = [max(1, len(p)) for p in pieces]; wsum = float(sum(weights))
        for i, p in enumerate(pieces):
            dur = total * weights[i] / wsum
            out.append(Cue(pos, pos + dur, wrap_lines(p))); pos += dur
    fixed = []
    for c in out:
        if fixed and c.start < fixed[-1].end: c.start = fixed[-1].end
        if c.end - c.start < min_dur: c.end = c.start + min_dur
        if c.end - c.start > max_dur: c.end = c.start + max_dur
        fixed.append(c)
    return fixed

def wrap_lines(text, width=42):
    if len(text) <= width or "\n" in text: return text
    mid = len(text) // 2
    cut = text.rfind(" ", 0, mid + 8)
    if cut <= 0: cut = text.find(" ", mid)
    return text if cut <= 0 else text[:cut].strip() + "\n" + text[cut:].strip()

# ---- cuts ----
def normalize_ranges(ranges, duration=None):
    rs = []
    for a, b in ranges:
        a, b = min(a, b), max(a, b)
        if duration: a, b = max(0.0, a), min(duration, b)
        if b - a > 0.05: rs.append((a, b))
    rs.sort(); merged = []
    for a, b in rs:
        if merged and a <= merged[-1][1] + 0.001: merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else: merged.append((a, b))
    return merged

def kept_segments(cut_ranges, duration, keep_only=False):
    cuts = normalize_ranges(cut_ranges, duration)
    if keep_only: return cuts
    segs = []; pos = 0.0
    for a, b in cuts:
        if a > pos: segs.append((pos, a))
        pos = max(pos, b)
    if duration and pos < duration: segs.append((pos, duration))
    return [(a, b) for a, b in segs if b - a > 0.05]

def shift_cues_through_cuts(cues, segments):
    """Map cues onto the edited timeline defined by kept segments."""
    out = []; offset = 0.0
    for a, b in segments:
        for c in cues:
            s, e = max(c.start, a), min(c.end, b)
            if e - s > 0.05:
                out.append(Cue(offset + (s - a), offset + (e - a), c.text))
        offset += b - a
    return sort_cues(out)

# ---- waveform / silence / timing (energy VAD, ported idea from web core) ----
def peaks_from_pcm(samples, buckets=600):
    if not samples: return []
    n = len(samples); per = max(1, n // buckets); peaks = []
    for i in range(0, n, per):
        chunk = samples[i:i + per]
        peaks.append(max(abs(x) for x in chunk) / 32768.0 if chunk else 0.0)
    top = max(peaks) if peaks else 0.0
    if 0.005 < top < 0.9:  # quiet recordings: normalize (capped) so wave/VAD work
        gain = min(8.0, 0.9 / top)
        peaks = [min(1.0, p * gain) for p in peaks]
    return peaks

def speech_segments(peaks, duration, threshold=0.08, min_gap=0.35, min_len=0.25):
    if not peaks or duration <= 0: return []
    step = duration / len(peaks); segs = []; start = None
    for i, p in enumerate(peaks):
        if p >= threshold and start is None: start = i * step
        if p < threshold and start is not None:
            segs.append([start, i * step]); start = None
    if start is not None: segs.append([start, duration])
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] <= min_gap: merged[-1][1] = s[1]
        else: merged.append(list(s))
    return [(a, b) for a, b in merged if b - a >= min_len]

def silence_ranges(peaks, duration, threshold=0.08, min_len=0.8):
    speech = speech_segments(peaks, duration, threshold)
    out = []; pos = 0.0
    for a, b in speech:
        if a - pos >= min_len: out.append((pos, a))
        pos = max(pos, b)
    if duration - pos >= min_len: out.append((pos, duration))
    return out

def improve_time_codes(cues, peaks, duration, window=1.5, threshold=0.08):
    """Snap cue edges to nearest speech onset/offset. Returns (new_cues, changed_count)."""
    segs = speech_segments(peaks, duration, threshold)
    if not segs: return [c.copy() for c in cues], 0
    onsets = [a for a, b in segs]; offsets = [b for a, b in segs]
    out = []; changed = 0
    for c in cues:
        n = c.copy()
        cand = [o for o in onsets if abs(o - c.start) <= window]
        if cand: n.start = min(cand, key=lambda o: abs(o - c.start))
        cand = [o for o in offsets if abs(o - c.end) <= window]
        if cand: n.end = min(cand, key=lambda o: abs(o - c.end))
        if n.end - n.start < 0.4: n = c.copy()
        if abs(n.start - c.start) > 0.08 or abs(n.end - c.end) > 0.08: changed += 1
        out.append(n)
    for i in range(1, len(out)):
        if out[i].start < out[i-1].end: out[i].start = out[i-1].end
        if out[i].end - out[i].start < 0.4: out[i].end = out[i].start + 0.4
    return out, changed

# ---- project ----
def project_to_json(video, cues, cuts, keep_only):
    return json.dumps({"app": "frame-studio-native", "version": 1, "video": video,
                       "cues": [c.to_dict() for c in cues],
                       "cuts": [list(r) for r in cuts], "keep_only": bool(keep_only)},
                      ensure_ascii=False, indent=1)

def project_from_json(text):
    d = json.loads(text)
    return (d.get("video", ""), [Cue.from_dict(c) for c in d.get("cues", [])],
            [tuple(r) for r in d.get("cuts", [])], bool(d.get("keep_only", False)))
