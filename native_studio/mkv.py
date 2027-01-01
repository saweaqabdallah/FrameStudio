# -*- coding: utf-8 -*-
"""MKV track workshop (MKVToolNix-style ideas, our own code).

Probe / extract / mux Matroska tracks with the bundled ffmpeg only --
no ffprobe assumption (the portable build treats ffprobe as optional),
no re-encoding: video/audio/existing subtitles/attachments are stream
copied, chapters preserved, and the new subtitle track gets proper
language/title/default/forced flags. Also ASS style presets
(Aegisub-style named styles, written from scratch).

Everything degrades honestly: without ffmpeg the functions return
"ffmpeg-needed" and subtitle editing keeps working, same as media.py.
See docs/PROGRAMS-RESEARCH.md for the research behind this module.
"""
import os, re

from . import media

# ---------------------------------------------------------------- languages
# Matroska players expect ISO 639-2 three-letter codes (ara, eng, ...).
_LANG2 = {"ar": "ara", "en": "eng", "fr": "fra", "de": "deu", "es": "spa",
          "it": "ita", "pt": "por", "ru": "rus", "tr": "tur", "fa": "fas",
          "ur": "urd", "hi": "hin", "zh": "zho", "ja": "jpn", "ko": "kor",
          "nl": "nld", "pl": "pol", "sv": "swe", "he": "heb", "id": "ind"}
_LANG_NAMES = {"arabic": "ara", "english": "eng", "french": "fra",
               "german": "deu", "spanish": "spa", "italian": "ita",
               "portuguese": "por", "russian": "rus", "turkish": "tur",
               "persian": "fas", "farsi": "fas", "urdu": "urd",
               "hindi": "hin", "chinese": "zho", "japanese": "jpn",
               "korean": "kor", "dutch": "nld", "polish": "pol",
               "swedish": "swe", "hebrew": "heb", "indonesian": "ind",
               "undetermined": "und", "unknown": "und"}

def normalize_language(value):
    """'ar'/'Arabic'/'ara' -> 'ara'. Anything unrecognised -> 'und'."""
    v = (value or "").strip().lower()
    if not v:
        return "und"
    if v in _LANG_NAMES:
        return _LANG_NAMES[v]
    if v in _LANG2:
        return _LANG2[v]
    if len(v) == 3 and v.isalpha():
        return v
    return "und"

# ------------------------------------------------------------------- probe
_DISPOSITIONS = ("default", "forced", "hearing impaired", "visual impaired",
                 "comment", "original", "karaoke", "dub", "lyrics",
                 "clean effects", "attached pic", "captions", "descriptions")
_STREAM_RE = re.compile(
    r"^\s*Stream #(\d+):(\d+)(?:\[[^\]]*\])?(?:\(([^)]*)\))?:\s*"
    r"(Video|Audio|Subtitle|Attachment|Data):\s*(.*)$")
_CHAPTER_RE = re.compile(
    r"^\s*Chapter #(\d+):(\d+):\s*start\s+([\d.]+),\s*end\s+([\d.]+)")
_INPUT_RE = re.compile(r"^Input #0,\s*([^,]+(?:,[^,]+)?),\s*from\s+'(.*)':\s*$")
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):([\d.]+)")
_META_RE = re.compile(r"^(\s+)([^:]+?)\s*:\s*(.*)$")

def parse_banner(text):
    """Parse `ffmpeg -i file` stderr into tracks/chapters/duration.

    Pure function (no process) so it is unit-testable on saved banners
    from any ffmpeg version. Track dicts carry: index (global stream
    index, for -map 0:N), kind (video/audio/subtitle/attachment/data),
    codec, language, title, default, forced, hearing_impaired,
    dispositions, details (raw remainder), metadata, plus best-effort
    width/height/fps (video) and sample_rate/channels (audio).
    """
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    info = {"ok": False, "error": "", "format": "", "duration": 0.0,
            "metadata": {}, "chapters": [], "tracks": []}
    target = None          # dict currently receiving Metadata: lines
    meta_indent = None     # indent of the current "Metadata:" header
    for line in text.replace("\r\n", "\n").split("\n"):
        m = _INPUT_RE.match(line)
        if m:
            info["format"] = m.group(1).strip()
            target, meta_indent = info["metadata"], None
            continue
        m = _DURATION_RE.search(line)
        if m and "Duration:" in line:
            info["duration"] = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                                + float(m.group(3)))
            meta_indent = None
            continue
        m = _CHAPTER_RE.match(line)
        if m:
            ch = {"index": int(m.group(2)), "start": float(m.group(3)),
                  "end": float(m.group(4)), "title": "", "metadata": {}}
            info["chapters"].append(ch)
            target, meta_indent = ch["metadata"], None
            continue
        m = _STREAM_RE.match(line)
        if m:
            kind, details = m.group(4).lower(), m.group(5).strip()
            codec_m = re.match(r"([A-Za-z0-9_]+)", details)
            low = details.lower()
            dispo = [d for d in _DISPOSITIONS if "(%s)" % d in low]
            track = {"index": int(m.group(2)), "kind": kind,
                     "codec": codec_m.group(1) if codec_m else "",
                     "language": (m.group(3) or "").strip(),
                     "title": "", "details": details, "metadata": {},
                     "dispositions": dispo,
                     "default": "default" in dispo,
                     "forced": "forced" in dispo,
                     "hearing_impaired": "hearing impaired" in dispo}
            if kind == "video":
                wh = re.search(r"(\d{2,5})x(\d{2,5})", details)
                if wh:
                    track["width"], track["height"] = int(wh.group(1)), int(wh.group(2))
                fps = re.search(r"([\d.]+)\s+fps", details)
                if fps:
                    track["fps"] = float(fps.group(1))
            elif kind == "audio":
                sr = re.search(r"(\d+)\s+Hz", details)
                if sr:
                    track["sample_rate"] = int(sr.group(1))
                ch_m = re.search(r"\d+\s+Hz,\s*([^,]+),", details)
                if ch_m:
                    track["channels"] = ch_m.group(1).strip()
            info["tracks"].append(track)
            target, meta_indent = track["metadata"], None
            continue
        if line.strip() == "Metadata:":
            meta_indent = len(line) - len(line.lstrip())
            continue
        if line.strip() in ("Chapters:",) or line.startswith("At least one"):
            meta_indent = None
            continue
        if meta_indent is not None and target is not None:
            m = _META_RE.match(line)
            if m and len(m.group(1)) > meta_indent:
                target[m.group(2).strip()] = m.group(3).strip()
                continue
            meta_indent = None
    for track in info["tracks"]:
        md = track["metadata"]
        track["title"] = md.get("title") or md.get("TITLE") or ""
        if not track["language"]:
            track["language"] = md.get("language") or md.get("LANGUAGE") or ""
        if track["kind"] == "attachment":
            track["filename"] = md.get("filename", "")
            track["mimetype"] = md.get("mimetype", "")
    for ch in info["chapters"]:
        ch["title"] = ch["metadata"].get("title", "")
    info["ok"] = bool(info["tracks"])
    if not info["ok"]:
        info["error"] = "probe-failed"
    return info

def probe(path):
    """Tracks/chapters inside a media file, via bundled ffmpeg only.

    Returns the parse_banner dict; on failure ok=False and error is one
    of "ffmpeg-needed" / "file-not-found" / "probe-failed". Note ffmpeg
    exits non-zero for a bare `-i` (no output file) -- that is expected
    and ignored; the banner on stderr is the data.
    """
    empty = {"ok": False, "error": "", "format": "", "duration": 0.0,
             "metadata": {}, "chapters": [], "tracks": []}
    ff = media.ffmpeg()
    if not ff:
        empty["error"] = "ffmpeg-needed"
        return empty
    if not path or not os.path.isfile(path):
        empty["error"] = "file-not-found"
        return empty
    try:
        r = media._run([ff, "-hide_banner", "-i", path], 30)
    except Exception:
        empty["error"] = "probe-failed"
        return empty
    return parse_banner(r.stderr)

def tracks_of_kind(info, kind):
    return [t for t in info.get("tracks", []) if t["kind"] == kind]

def subtitle_tracks(info):
    return tracks_of_kind(info, "subtitle")

def audio_tracks(info):
    return tracks_of_kind(info, "audio")

def attachments(info):
    return tracks_of_kind(info, "attachment")

# ----------------------------------------------------------------- extract
# Image subtitles are pictures, not text: extracting them to SRT needs
# OCR (Subtitle Edit territory, parked -- see PROGRAMS-RESEARCH.md).
IMAGE_SUB_CODECS = frozenset(("hdmv_pgs_subtitle", "dvd_subtitle",
                              "dvb_subtitle", "xsub", "hdmv_text_subtitle"))

def _guard(path, out):
    """Common checks. Returns an error code string or ''."""
    if not media.ffmpeg():
        return "ffmpeg-needed"
    if not path or not os.path.isfile(path):
        return "file-not-found"
    if out and os.path.abspath(out) == os.path.abspath(path):
        return "output-is-input"      # never overwrite the original
    return ""

def _finish(cmd, out, timeout=3600):
    """Run ffmpeg; success means rc 0 and a non-empty output file.
    A failed run deletes its partial output so nobody opens a stub --
    but never a file that already existed before the run."""
    existed = os.path.isfile(out)
    try:
        r = media._run(cmd, timeout)
    except Exception as e:
        return False, str(e)
    if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0:
        return True, "ok"
    if not existed:
        try:
            if os.path.isfile(out):
                os.remove(out)
        except OSError:
            pass
    tail = r.stderr.decode("utf-8", "replace").strip().splitlines()
    return False, tail[-1] if tail else "ffmpeg-failed"

def _pick(info, kind, ordinal, stream_index):
    """Resolve a track by ordinal among its kind, or global stream index."""
    pool = tracks_of_kind(info, kind)
    if stream_index is not None:
        for t in pool:
            if t["index"] == stream_index:
                return t
        return None
    if 0 <= (ordinal or 0) < len(pool):
        return pool[ordinal or 0]
    return None

def extract_subtitle(path, out, subtitle_index=0, stream_index=None):
    """Embedded subtitle track -> .srt/.ass file. Returns (ok, message).

    subtitle_index counts subtitle tracks only (0 = first subtitle),
    matching how a UI lists them; stream_index is the global ffmpeg
    stream number instead. Stream-copies when the codec already matches
    the output (ASS styles survive byte-for-byte), converts otherwise.
    Image subtitles return (False, "image-subtitle-needs-ocr").
    """
    err = _guard(path, out)
    if err:
        return False, err
    ext = os.path.splitext(out)[1].lower().lstrip(".")
    if ext == "ssa":
        ext = "ass"
    if ext not in ("srt", "ass"):
        return False, "unsupported-subtitle-format"
    info = probe(path)
    if not info["ok"]:
        return False, info["error"] or "probe-failed"
    track = _pick(info, "subtitle", subtitle_index, stream_index)
    if track is None:
        return False, "no-subtitle-track"
    if track["codec"] in IMAGE_SUB_CODECS:
        return False, "image-subtitle-needs-ocr"
    copy_ok = ((ext == "srt" and track["codec"] == "subrip")
               or (ext == "ass" and track["codec"] in ("ass", "ssa")))
    cmd = [media.ffmpeg(), "-y", "-v", "error", "-i", path,
           "-map", "0:%d" % track["index"], "-map_chapters", "-1",
           "-c:s", "copy" if copy_ok else ext, out]
    return _finish(cmd, out)

_AUDIO_ENCODERS = {"wav": "pcm_s16le", "mp3": "libmp3lame", "m4a": "aac",
                   "aac": "aac", "ogg": "libvorbis", "opus": "libopus",
                   "flac": "flac", "ac3": "ac3"}

def extract_audio(path, out, audio_index=0, stream_index=None):
    """Audio track -> file, stream-copied when the container allows it
    (aac->.m4a, mp3->.mp3, ...), re-encoded otherwise ("ok-reencoded").
    .wav is always decoded to PCM. Returns (ok, message)."""
    err = _guard(path, out)
    if err:
        return False, err
    ext = os.path.splitext(out)[1].lower().lstrip(".")
    info = probe(path)
    if not info["ok"]:
        return False, info["error"] or "probe-failed"
    track = _pick(info, "audio", audio_index, stream_index)
    if track is None:
        return False, "no-audio-track"
    base = [media.ffmpeg(), "-y", "-v", "error", "-i", path,
            "-map", "0:%d" % track["index"], "-map_chapters", "-1", "-vn"]
    if ext != "wav":
        ok, _msg = _finish(base + ["-c:a", "copy", out], out)
        if ok:
            return True, "ok"
    encoder = _AUDIO_ENCODERS.get(ext)
    if not encoder:
        return False, "unsupported-audio-format"
    ok, msg = _finish(base + ["-c:a", encoder, out], out)
    return (True, "ok-reencoded") if ok else (False, msg)

def extract_attachment(path, out, attachment_index=0):
    """Embedded attachment (font, cover) -> file. (ok, message).
    ffmpeg's -dump_attachment writes the file then exits non-zero for
    having no output, so success is judged by the file, not the code."""
    err = _guard(path, out)
    if err:
        return False, err
    info = probe(path)
    if not info["ok"]:
        return False, info["error"] or "probe-failed"
    if not (0 <= attachment_index < len(attachments(info))):
        return False, "no-attachment"
    cmd = [media.ffmpeg(), "-y", "-v", "error",
           "-dump_attachment:t:%d" % attachment_index, out, "-i", path]
    try:
        media._run(cmd, 120)
    except Exception as e:
        return False, str(e)
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return True, "ok"
    return False, "ffmpeg-failed"

# --------------------------------------------------------------------- mux
_SUB_EXTS = ("srt", "ass", "ssa", "vtt")

def _normalize_subs(subtitles, language, title, default, forced, hearing):
    """str | dict | [str|dict] -> [ {path,language,title,default,...} ].
    The convenience parameters describe the first/only track; later
    tracks default to not-default unless their dict says otherwise."""
    if isinstance(subtitles, (str, dict)):
        subtitles = [subtitles]
    out = []
    for i, item in enumerate(subtitles or []):
        d = {"path": item} if isinstance(item, str) else dict(item)
        d.setdefault("language", language if i == 0 else "und")
        d.setdefault("title", title if i == 0 else None)
        d.setdefault("default", bool(default) if i == 0 else False)
        d.setdefault("forced", bool(forced) if i == 0 else False)
        d.setdefault("hearing_impaired", bool(hearing) if i == 0 else False)
        out.append(d)
    return out

def build_mux_command(ffmpeg, video, subs, out, existing_subtitles=0,
                      keep_existing_subtitles=True, keep_attachments=True,
                      keep_chapters=True):
    """The exact ffmpeg argv for mux_subtitles (pure, so a UI can show
    it MKVToolNix-style and tests can assert it without running ffmpeg).

    Explicit per-kind maps instead of `-map 0`: data streams (timed
    ID3 etc.) are the usual reason a naive remux fails, and they carry
    nothing we need. Optional maps (`0:a?`) keep silent videos working.
    Clearing another track's default uses `-disposition:s:N -default`,
    which preserves its forced flag (plain `0` would clear both).
    Only the first track asking for default gets it.
    """
    cmd = [ffmpeg, "-y", "-v", "error", "-i", video]
    for s in subs:
        cmd += ["-i", s["path"]]
    cmd += ["-map", "0:v?", "-map", "0:a?"]
    if keep_existing_subtitles:
        cmd += ["-map", "0:s?"]
    if keep_attachments:
        cmd += ["-map", "0:t?"]
    for i in range(len(subs)):
        cmd += ["-map", "%d:s" % (i + 1)]
    cmd += ["-map_chapters", "0" if keep_chapters else "-1",
            "-map_metadata", "0", "-c", "copy"]
    first_default = None
    for i, s in enumerate(subs):
        if s.get("default") and first_default is None:
            first_default = existing_subtitles + i
    total = existing_subtitles + len(subs)
    for i, s in enumerate(subs):
        n = existing_subtitles + i
        cmd += ["-metadata:s:s:%d" % n,
                "language=%s" % normalize_language(s.get("language"))]
        if s.get("title"):
            clean = " ".join(str(s["title"]).split())
            cmd += ["-metadata:s:s:%d" % n, "title=%s" % clean]
        flags = []
        if n == first_default:
            flags.append("default")
        if s.get("forced"):
            flags.append("forced")
        if s.get("hearing_impaired"):
            flags.append("hearing_impaired")
        cmd += ["-disposition:s:%d" % n, "+".join(flags) if flags else "0"]
    if first_default is not None:
        for n in range(total):
            if n != first_default:
                cmd += ["-disposition:s:%d" % n, "-default"]
    cmd.append(out)
    return cmd

def mux_subtitles(video, subtitles, out, language="ara", title=None,
                  default=True, forced=False, hearing_impaired=False,
                  keep_existing_subtitles=True, keep_attachments=True,
                  keep_chapters=True):
    """Export a new MKV with subtitle track(s) muxed in. (ok, message).

    Video/audio/existing subtitles/attachments are stream-copied (no
    re-encode, seconds even on old PCs), chapters preserved. subtitles
    is a path, a dict, or a list mixing both; dict keys: path,
    language, title, default, forced, hearing_impaired. The original
    file is never overwritten (output-is-input is refused).
    """
    err = _guard(video, out)
    if err:
        return False, err
    if os.path.splitext(out)[1].lower() != ".mkv":
        return False, "output-must-be-mkv"
    subs = _normalize_subs(subtitles, language, title, default, forced,
                           hearing_impaired)
    if not subs:
        return False, "no-subtitle-file"
    for s in subs:
        if not s.get("path") or not os.path.isfile(s["path"]):
            return False, "subtitle-not-found"
        if os.path.splitext(s["path"])[1].lower().lstrip(".") not in _SUB_EXTS:
            return False, "unsupported-subtitle-format"
    info = probe(video)
    if not info["ok"]:
        return False, info["error"] or "probe-failed"
    if not (tracks_of_kind(info, "video") or tracks_of_kind(info, "audio")):
        return False, "no-audio-or-video"
    existing = len(subtitle_tracks(info)) if keep_existing_subtitles else 0
    cmd = build_mux_command(media.ffmpeg(), video, subs, out, existing,
                            keep_existing_subtitles, keep_attachments,
                            keep_chapters)
    return _finish(cmd, out)

# ------------------------------------------------------------- ASS presets
# Named styles, Aegisub-style. Colours are ASS &HAABBGGRR (alpha, blue,
# green, red). Fonts are Windows system fonts with good Arabic coverage
# (Tahoma/Arial) -- nothing is bundled or copied from anywhere.
ASS_STYLE_FORMAT = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
    "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, Encoding")

def ass_colour(r, g, b, alpha=0):
    """RGB (+alpha 0=opaque..255=transparent) -> ASS &HAABBGGRR string."""
    clamp = lambda v: max(0, min(255, int(v)))
    return "&H%02X%02X%02X%02X" % (clamp(alpha), clamp(b), clamp(g), clamp(r))

_BASE_STYLE = {"fontname": "Arial", "fontsize": 36,
               "primary": ass_colour(255, 255, 255),
               "secondary": ass_colour(255, 0, 0),
               "outline_colour": ass_colour(0, 0, 0),
               "back_colour": ass_colour(0, 0, 0, 100),
               "bold": 0, "italic": 0, "border_style": 1,
               "outline": 2, "shadow": 1, "alignment": 2,
               "margin_l": 20, "margin_r": 20, "margin_v": 30}

ASS_PRESETS = {
    "classic": dict(_BASE_STYLE, label="Classic white",
                    label_ar="أبيض كلاسيك"),
    "arabic-big": dict(_BASE_STYLE, label="Big Arabic", label_ar="عربي كبير",
                       fontname="Tahoma", fontsize=42, bold=-1,
                       outline=3, margin_v=36),
    "grandpa-huge": dict(_BASE_STYLE, label="Huge (easy reading)",
                         label_ar="ضخم لسهولة القراءة", fontname="Tahoma",
                         fontsize=54, bold=-1, outline=4, shadow=2,
                         margin_v=40),
    "cinema-yellow": dict(_BASE_STYLE, label="Cinema yellow",
                          label_ar="أصفر سينما",
                          primary=ass_colour(255, 255, 0), outline=2),
    "top": dict(_BASE_STYLE, label="Top of screen", label_ar="فوق الشاشة",
                fontsize=32, alignment=8),
    "center-sign": dict(_BASE_STYLE, label="Centred (signs)",
                        label_ar="في النص (لافتات)", fontsize=32,
                        alignment=5, margin_v=10),
    "karaoke": dict(_BASE_STYLE, label="Karaoke", label_ar="كاريوكي",
                    fontsize=40, bold=-1,
                    secondary=ass_colour(255, 255, 0)),
}

def _style_line(name, style):
    s = dict(_BASE_STYLE)
    s.update({k: v for k, v in (style or {}).items()
              if k in _BASE_STYLE})
    font = str(s["fontname"]).replace(",", " ").strip() or "Arial"
    name = str(name).replace(",", " ").strip() or "Default"
    return ("Style: %s,%s,%d,%s,%s,%s,%s,%d,%d,0,0,100,100,0,0,%d,%d,%d,"
            "%d,%d,%d,%d,1" % (
                name, font, int(s["fontsize"]), s["primary"], s["secondary"],
                s["outline_colour"], s["back_colour"], int(s["bold"]),
                int(s["italic"]), int(s["border_style"]), int(s["outline"]),
                int(s["shadow"]), int(s["alignment"]), int(s["margin_l"]),
                int(s["margin_r"]), int(s["margin_v"])))

def ass_header(preset="classic", title="Frame Studio Native",
               play_res_x=1280, play_res_y=720, extra_styles=None):
    """ASS [Script Info] + [V4+ Styles] + [Events] header for a preset.

    preset is a name from ASS_PRESETS or a style dict merged over the
    classic base. The main style is always named "Default" so dialogue
    lines never depend on the preset name. extra_styles is an optional
    {name: style-dict} for e.g. a second speaker colour.
    """
    if isinstance(preset, dict):
        style = preset
    elif preset in ASS_PRESETS:
        style = ASS_PRESETS[preset]
    else:
        raise ValueError("unknown ASS preset: %r" % (preset,))
    clean_title = " ".join(str(title).split()) or "Frame Studio Native"
    lines = ["[Script Info]", "Title: %s" % clean_title,
             "ScriptType: v4.00+", "PlayResX: %d" % int(play_res_x),
             "PlayResY: %d" % int(play_res_y),
             "ScaledBorderAndShadow: yes", "WrapStyle: 0", "",
             "[V4+ Styles]", "Format: " + ASS_STYLE_FORMAT,
             _style_line("Default", style)]
    for name in sorted((extra_styles or {}).keys()):
        lines.append(_style_line(name, extra_styles[name]))
    lines += ["", "[Events]",
              "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
              "MarginV, Effect, Text"]
    return "\n".join(lines) + "\n"

def fmt_ass_time(t):
    """Seconds -> H:MM:SS.cc (ASS centiseconds)."""
    t = max(0.0, float(t))
    cs = int(round((t - int(t)) * 100))
    s = int(t)
    if cs == 100:
        s, cs = s + 1, 0
    return "%d:%02d:%02d.%02d" % (s // 3600, (s % 3600) // 60, s % 60, cs)

def cues_to_ass(cues, preset="classic", title="Frame Studio Native",
                play_res_x=1280, play_res_y=720, extra_styles=None):
    """Cues (core.Cue objects or dicts) -> complete styled .ass text.
    A cue dict may carry "style" to use an extra_styles name."""
    out = [ass_header(preset, title, play_res_x, play_res_y, extra_styles)]
    for c in cues or []:
        if isinstance(c, dict):
            start, end = c.get("start", 0), c.get("end", 0)
            text, style = c.get("text", ""), c.get("style", "Default")
        else:
            start, end, text, style = c.start, c.end, c.text, "Default"
        text = str(text).strip().replace("\r\n", "\n").replace("\n", "\\N")
        style = str(style).replace(",", " ").strip() or "Default"
        out.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s"
                   % (fmt_ass_time(start), fmt_ass_time(end), style, text))
    return "\n".join(out) + "\n"
