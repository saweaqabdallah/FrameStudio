# -*- coding: utf-8 -*-
"""Auto-subtitles: offline whisper.cpp / Vosk if user installed them;
optional ONLINE Gemini using the key halwa saved in the web app config.
Core app never needs any of this. Keys are never logged or echoed."""
import base64, glob, json, os, subprocess, sys, tempfile, urllib.request, urllib.error
from . import core, media, portable

APP_DIR = media.APP_DIR

def find_whisper():
    for name in ("whisper-cli", "whisper", "main"):
        for cand in (os.path.join(APP_DIR, "tools", name + ".exe"),
                     os.path.join(APP_DIR, "tools", name)):
            if os.path.isfile(cand): return cand
    import shutil
    return shutil.which("whisper-cli")

def find_whisper_model():
    models = sorted(glob.glob(os.path.join(portable.data_dir(), "models", "ggml*.bin")))
    models += sorted(glob.glob(os.path.join(APP_DIR, "models", "ggml*.bin")))
    return models[0] if models else None

def find_vosk_model():
    for d in sorted(glob.glob(os.path.join(portable.data_dir(), "models", "vosk*"))) + sorted(glob.glob(os.path.join(APP_DIR, "models", "vosk*"))):
        if os.path.isdir(d): return d
    return None

def offline_status():
    return {"whisper": find_whisper(), "whisper_model": find_whisper_model(),
            "vosk_model": find_vosk_model()}

def transcribe_whisper(video, language="auto"):
    exe, model = find_whisper(), find_whisper_model()
    if not exe or not model: return None, "whisper-not-installed"
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    wav = os.path.join(tmp, "audio.wav")
    if not media.extract_wav16k(video, wav): return None, "ffmpeg-needed"
    out_base = os.path.join(tmp, "out")
    cmd = [exe, "-m", model, "-f", wav, "-osrt", "-of", out_base, "-l", language, "-t", "2"]
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=7200, **kw)
    except Exception as e:
        return None, str(e)
    srt = out_base + ".srt"
    if r.returncode != 0 or not os.path.isfile(srt):
        return None, "whisper-failed: " + r.stderr.decode("utf-8", "replace")[-300:]
    with open(srt, "r", encoding="utf-8", errors="replace") as f:
        return core.organize_cues(core.parse_srt(f.read())), "ok"

def transcribe_vosk(video):
    model_dir = find_vosk_model()
    if not model_dir: return None, "vosk-not-installed"
    try:
        from vosk import Model, KaldiRecognizer
    except Exception:
        return None, "vosk-module-missing"
    import wave
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    wav = os.path.join(tmp, "audio.wav")
    if not media.extract_wav16k(video, wav): return None, "ffmpeg-needed"
    wf = wave.open(wav, "rb")
    rec = KaldiRecognizer(Model(model_dir), wf.getframerate()); rec.SetWords(True)
    cues = []
    while True:
        data = wf.readframes(4000)
        if not data: break
        if rec.AcceptWaveform(data):
            cues += _vosk_cues(json.loads(rec.Result()))
    cues += _vosk_cues(json.loads(rec.FinalResult()))
    return core.organize_cues(cues), "ok"

def _vosk_cues(res):
    words = res.get("result") or []
    if not words:
        t = (res.get("text") or "").strip()
        return []
    return [core.Cue(words[0]["start"], words[-1]["end"], res.get("text", ""))]

# ---- optional ONLINE Gemini (clearly labelled; reuses web-app saved key) ----
def saved_gemini_key():
    paths = [key_config_path()]
    appdata = os.environ.get("APPDATA")
    if appdata: paths.append(os.path.join(appdata, "FrameStudio", "config.json"))
    paths.append(os.path.expanduser("~/.config/FrameStudio/config.json"))
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            key = (d.get("gemini_api_key") or d.get("api_key") or "").strip()
            if key: return key
        except Exception:
            continue
    return ""

def key_config_path():
    # Portable: key lives in Data/ beside settings. Warned in UI/README:
    # never share the Data folder (Telegram tdata lesson).
    return os.path.join(portable.data_dir(), "config.json")
    return os.path.expanduser("~/.config/FrameStudio/config.json")

def save_gemini_key(key):
    """Save the user's own key on their device only. Never logged/echoed."""
    key = (key or "").strip()
    if not key: return False
    path = key_config_path()
    try:
        d = {}
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f: d = json.load(f)
        d["gemini_api_key"] = key
        folder = os.path.dirname(path)
        if not os.path.isdir(folder): os.makedirs(folder)
        with open(path, "w", encoding="utf-8") as f: json.dump(d, f)
        try: os.chmod(path, 0o600)
        except Exception: pass
        return True
    except Exception:
        return False

def transcribe_gemini(video, duration, language="auto", progress=None):
    key = saved_gemini_key()
    if not key: return None, "no-key"
    if not media.ffmpeg(): return None, "ffmpeg-needed"
    chunk = 120.0
    cues = []; tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    starts = [i * chunk for i in range(int(duration // chunk) + 1)] if duration else [0.0]
    for si, start in enumerate(starts):
        if duration and start >= duration: break
        wav = os.path.join(tmp, "c%d.wav" % si)
        if not media.extract_wav16k(video, wav, start, chunk):
            return None, "ffmpeg-failed"
        with open(wav, "rb") as f: audio = base64.b64encode(f.read()).decode("ascii")
        lang = {"ar": "Arabic (Egyptian dialect if spoken)", "en": "English"}.get(language, "the spoken language")
        prompt = ("Transcribe the speech in this audio in %s. Return ONLY a JSON array of "
                  "{\"start\":seconds,\"end\":seconds,\"text\":\"...\"} with times relative to this clip. "
                  "Short subtitle lines, no commentary." % lang)
        body = json.dumps({"contents": [{"parts": [{"text": prompt},
                            {"inline_data": {"mime_type": "audio/wav", "data": audio}}]}],
                           "generationConfig": {"responseMimeType": "application/json"}}).encode("utf-8")
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
            data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return None, "gemini-http-%d" % e.code
        except Exception as e:
            return None, "network: %s" % type(e).__name__
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            for item in json.loads(text):
                cues.append(core.Cue(start + float(item["start"]), start + float(item["end"]),
                                     str(item["text"])))
        except Exception:
            continue
        if progress: progress(si + 1, len(starts))
    if not cues: return None, "no-speech"
    return core.organize_cues(cues), "ok"
