# -*- coding: utf-8 -*-
"""Auto-subtitles: offline whisper.cpp / Vosk if user installed them;
optional ONLINE Gemini using the key halwa saved in the web app config.
Core app never needs any of this. Keys are never logged or echoed."""
import base64, glob, hashlib, json, os, re, shutil, ssl, subprocess, sys, tempfile, urllib.request, urllib.error
from . import core, media, portable

APP_DIR = media.APP_DIR

WHISPER_MODELS = [
    {"name": "ggml-tiny-q5_1.bin", "size_mb": 31,
     "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny-q5_1.bin",
     "sha256": "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7",
     "label": "Whisper tiny (31 ميجا، أسرع)"},
    {"name": "ggml-base-q5_1.bin", "size_mb": 57,
     "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin",
     "sha256": "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898",
     "label": "Whisper base (57 ميجا، أدق)"},
]


def find_whisper():
    for name in ("whisper-cli", "whisper", "main"):
        for cand in (os.path.join(APP_DIR, "tools", name + ".exe"),
                     os.path.join(APP_DIR, "tools", name)):
            if os.path.isfile(cand): return cand
    import shutil
    return shutil.which("whisper-cli")

def find_whisper_model():
    # Ignore partial/corrupt leftovers: .part files never match, and a
    # real ggml model is tens of MB (tiny is 31MB), so tiny stubs from
    # an interrupted download must not look "installed".
    models = sorted(glob.glob(os.path.join(portable.data_dir(), "models", "ggml*.bin")))
    models += sorted(glob.glob(os.path.join(APP_DIR, "models", "ggml*.bin")))
    for m in models:
        try:
            if os.path.getsize(m) >= 10 * 1024 * 1024:
                return m
        except OSError:
            continue
    return None

def find_vosk_model():
    for d in sorted(glob.glob(os.path.join(portable.data_dir(), "models", "vosk*"))) + sorted(glob.glob(os.path.join(APP_DIR, "models", "vosk*"))):
        if os.path.isdir(os.path.join(d, "am")): return d
    return None

def offline_status():
    return {"whisper": find_whisper(), "whisper_model": find_whisper_model(),
            "vosk_model": find_vosk_model()}

def _cleanup_tmp(tmp):
    """Extracted audio is private: always delete the ASR temp folder."""
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        try: os.remove(tmp)
        except OSError: pass


def transcribe_whisper(video, language="auto"):
    exe, model = find_whisper(), find_whisper_model()
    if not exe or not model: return None, "whisper-not-installed"
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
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
    finally:
        _cleanup_tmp(tmp)

def transcribe_vosk(video):
    """Offline Vosk via bundled libvosk + Data/models model. (cues, msg)"""
    from . import vosk_engine
    return vosk_engine.transcribe(video)

def _dpapi(data, protect=True):
    """Windows DPAPI (crypt32, present since Win7): encrypt/decrypt for
    the current user only. Returns bytes or None off Windows/on error.
    A copied Data folder then does NOT expose the key on another PC."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]
        buf = ctypes.create_string_buffer(data, len(data))
        src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        dst = Blob()
        crypt32 = ctypes.windll.crypt32
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        if not fn(ctypes.byref(src), None, None, None, None, 0,
                  ctypes.byref(dst)):
            return None
        try:
            return ctypes.string_at(dst.pbData, dst.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(dst.pbData)
    except Exception:
        return None


def saved_gemini_key():
    paths = [key_config_path()]
    appdata = os.environ.get("APPDATA")
    if appdata: paths.append(os.path.join(appdata, "FrameStudio", "config.json"))
    paths.append(os.path.expanduser("~/.config/FrameStudio/config.json"))
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            enc = d.get("gemini_api_key_dpapi")
            if enc:
                raw = _dpapi(base64.b64decode(enc), protect=False)
                if raw:
                    return raw.decode("utf-8").strip()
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
        enc = _dpapi(key.encode("utf-8"), protect=True)
        if enc:
            d["gemini_api_key_dpapi"] = base64.b64encode(enc).decode("ascii")
            d.pop("gemini_api_key", None); d.pop("api_key", None)
        else:
            # Non-Windows: plaintext in Data/config.json (chmod 600).
            # UI/README warn: never share the Data folder.
            d["gemini_api_key"] = key
        folder = os.path.dirname(path)
        if not os.path.isdir(folder): os.makedirs(folder)
        with open(path, "w", encoding="utf-8") as f: json.dump(d, f)
        try: os.chmod(path, 0o600)
        except Exception: pass
        return True
    except Exception:
        return False


# ---- Gemini: robust parse (ported from web ai_service), never silent ----
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
_LANG_PROMPT = {
    "ar": "The speech is Arabic, likely Egyptian dialect (ar-EG). "
          "Transcribe verbatim in the dialect as spoken; keep English "
          "words in English. Do not translate to Fusha.",
    "en": "The speech is English. Transcribe verbatim.",
    "auto": "Detect the spoken language (often Egyptian Arabic). "
            "Transcribe verbatim in that language/dialect; keep "
            "code-switched English words in English.",
}

def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()

def parse_seconds(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        for f in ("seconds", "second", "value"):
            if f in value:
                return parse_seconds(value[f])
        return None
    if isinstance(value, str):
        text = value.strip().replace(",", ".")
        try:
            return float(text)
        except ValueError:
            pass
        try:
            nums = [float(x) for x in text.split(":")]
        except ValueError:
            return None
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None

def parse_gemini_text(raw, offset=0.0, chunk_dur=None):
    """(cues, error_code). Repairs fences/wrappers/alt keys/MM:SS times.
    Empty cue list with error None = model heard no speech (valid).
    Unparseable reply returns error 'parse_error', never silent drop."""
    if raw is None:
        return None, "parse_error"
    text = str(raw).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    data = None
    for candidate in (text,):
        try:
            data = json.loads(candidate); break
        except ValueError:
            pass
    if data is None:
        for opener, closer in (("{", "}"), ("[", "]")):
            a, b = text.find(opener), text.rfind(closer)
            if a != -1 and b > a:
                frag = re.sub(r",\s*([}\]])", r"\1", text[a:b + 1])
                try:
                    data = json.loads(frag); break
                except ValueError:
                    data = None
    if data is None:
        return None, "parse_error"
    items = None
    if isinstance(data, dict):
        for f in ("cues", "segments", "subtitles", "lines", "result"):
            if isinstance(data.get(f), list):
                items = data[f]; break
        if items is None and ("text" in data or "start" in data):
            items = [data]
    elif isinstance(data, list):
        items = data
    if items is None:
        return None, "parse_error"
    cues = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cue_text = item.get("text") or item.get("transcript") or item.get("content") or ""
        cue_text = " ".join(str(cue_text).split()).strip()
        if not cue_text or cue_text.startswith("["):
            continue
        start = parse_seconds(item.get("start", item.get(
            "startTime", item.get("begin", item.get("from")))))
        end = parse_seconds(item.get("end", item.get(
            "endTime", item.get("finish", item.get("to")))))
        if start is None:
            continue
        start = max(0.0, start)
        if end is None or end <= start:
            end = start + 1.0
        if chunk_dur:
            start = min(start, float(chunk_dur)); end = min(end, float(chunk_dur))
        if end <= start:
            continue
        cues.append(core.Cue(offset + start, offset + end, cue_text))
    cues.sort(key=lambda c: (c.start, c.end))
    return cues, None

def dedupe_cues(cues):
    """Drop boundary duplicates from overlapping chunks: same normalized
    text starting within 2.5s of a kept cue."""
    def norm(t):
        return re.sub(r"[^\w\u0600-\u06FF ]", "", t.lower()).strip()
    out = []
    for c in sorted(cues, key=lambda c: c.start):
        if any(norm(c.text) == norm(k.text) and abs(c.start - k.start) < 2.5
               for k in out[-4:]):
            continue
        out.append(c)
    return out

def gemini_error_ar(code):
    return {
        "no-key": "مفيش مفتاح Gemini محفوظ. الصقه في إعدادات المفتاح الأول.",
        "ffmpeg-needed": "أدوات الفيديو ناقصة من النسخة دي. نزّل النسخة من جديد.",
        "ffmpeg-failed": "ما قدرتش أطلع الصوت من الفيديو ده.",
        "duration-unknown": "ما عرفتش طول الفيديو، فمش هسمع أول دقيقتين بس وأسكت. افتح الفيديو من جديد أو جرّب محرك أوفلاين.",
        "parse_error": "Gemini رد بس الرد ما اتقراش. جرّب تاني أو جرّب محرك أوفلاين.",
        "no-speech": "ما سمعتش كلام واضح في الفيديو. لو فيه كلام فعلًا، جرّب محرك تاني.",
        "quota": "حصة Gemini المجانية خلصت دلوقتي. استنى شوية أو جرّب أوفلاين.",
        "key-rejected": "المفتاح اترفض. اتأكد إنه صح ومنسوخ كامل.",
        "model": "نموذج Gemini مش متاح دلوقتي. جرّب تاني بعد شوية.",
        "network": "مفيش اتصال بجوجل. اتأكد من النت وجرّب تاني.",
        "vosk-model-missing": "نموذج Vosk العربي مش موجود. من «اسمع واكتب» دوس «نزّل نموذج Vosk» (318 ميجا مرة واحدة) أو استورده، أو جرّب Gemini.",
        "whisper-not-installed": "نموذج Whisper مش موجود. من «اسمع واكتب» نزّل نموذج Whisper (31 أو 57 ميجا مرة واحدة) أو استورده، أو جرّب Gemini.",
        "vosk-lib-missing": "مكتبة Vosk مش موجودة في النسخة دي. جرّب Gemini أو Whisper.",
        "tls": "مشكلة شهادات اتصال على الجهاز. جرّب أوفلاين أو حدّث ويندوز.",
    }.get(code, "حصلت مشكلة في السماع (%s). جرّب تاني أو محرك تاني." % code)

def _gemini_call(model, prompt, key, audio_b64=None):
    parts = [{"text": prompt}]
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/wav", "data": audio_b64}})
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"responseMimeType": "application/json"}}).encode("utf-8")
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
        data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=180, context=_ssl_context()) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["candidates"][0]["content"]["parts"][0]["text"]

def test_gemini_key(key=None):
    """(ok, error_code). Tiny call, no audio, key never logged."""
    key = key or saved_gemini_key()
    if not key:
        return False, "no-key"
    try:
        _gemini_call(GEMINI_MODELS[0], 'Reply with JSON {"ok": true}', key)
        return True, None
    except urllib.error.HTTPError as e:
        return False, {400: "key-rejected", 401: "key-rejected",
                       403: "key-rejected", 429: "quota",
                       404: "model"}.get(e.code, "network")
    except ssl.SSLError:
        return False, "tls"
    except Exception:
        return False, "network"

def transcribe_gemini(video, duration, language="auto", progress=None):
    key = saved_gemini_key()
    if not key: return None, "no-key"
    if not media.ffmpeg(): return None, "ffmpeg-needed"
    if not duration:
        duration = media.probe_duration(video)
    if not duration:
        return None, "duration-unknown"  # never silently take 120s only
    chunk, overlap = 120.0, 2.0
    step = chunk - overlap
    cues = []; tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
        return _transcribe_gemini_chunks(video, duration, language, progress, key, tmp, chunk, step)
    finally:
        _cleanup_tmp(tmp)


def _transcribe_gemini_chunks(video, duration, language, progress, key, tmp, chunk, step):
    cues = []
    starts = []
    t = 0.0
    while t < duration:
        starts.append(t)
        t += step
    for si, start in enumerate(starts):
        wav = os.path.join(tmp, "c%d.wav" % si)
        if not media.extract_wav16k(video, wav, start, chunk):
            return None, "ffmpeg-failed"
        with open(wav, "rb") as f: audio = base64.b64encode(f.read()).decode("ascii")
        lang = _LANG_PROMPT.get(language, _LANG_PROMPT["auto"])
        got, last_err = None, None
        for model in GEMINI_MODELS:
            for strict in (False, True):
                prompt = (
                    "You are a professional subtitle transcriber. Listen to the "
                    "attached audio and transcribe ONLY the spoken words. " + lang +
                    "\nReturn ONLY one JSON object, no markdown: "
                    '{"language": "ar-EG", "cues": [{"start": 0.0, "end": 2.5, "text": "..."}]}'
                    "\nstart/end are seconds from the START of this clip. One cue per "
                    "natural phrase, 1-6 seconds, in order, no overlaps. Speech only: "
                    "no music notes, no speaker labels, no translation. "
                    "If no clear speech return {\"language\": \"\", \"cues\": []}."
                    + ("\nIMPORTANT: previous reply was not valid JSON; reply JSON only."
                       if strict else ""))
                try:
                    raw = _gemini_call(model, prompt, key, audio)
                except urllib.error.HTTPError as e:
                    last_err = {400: "key-rejected", 401: "key-rejected",
                                403: "key-rejected", 429: "quota",
                                404: "model"}.get(e.code, "network")
                    break  # next model / give up with named error
                except ssl.SSLError:
                    return None, "tls"
                except Exception:
                    return None, "network"
                got, err = parse_gemini_text(raw, start, chunk)
                if err is None:
                    break
                last_err = err
            if got is not None:
                break
        if got is None:
            return None, last_err or "parse_error"
        cues.extend(got)
        if progress: progress(si + 1, len(starts))
    cues = dedupe_cues(cues)
    if not cues: return None, "no-speech"
    return core.organize_cues(cues), "ok"


def download_model(url, dest, progress=None, sha256=None):
    """Atomic stream download: writes dest+'.part', verifies size and
    SHA-256 when given, then renames. A failed/partial/mismatched
    download is deleted and never looks installed. (ok, msg)"""
    part = dest + ".part"
    try:
        folder = os.path.dirname(dest)
        if folder:
            os.makedirs(folder, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "FrameStudio"})
        h = hashlib.sha256(); done = 0
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                f.write(chunk); h.update(chunk); done += len(chunk)
                if progress and total:
                    progress(done / float(total))
        if total and done != total:
            raise IOError("short download %d/%d" % (done, total))
        if sha256 and h.hexdigest() != sha256:
            _cleanup_tmp(part)
            return False, "sha-mismatch"
        os.replace(part, dest)
        return True, "ok"
    except Exception as e:
        _cleanup_tmp(part)
        return False, "network: %s" % type(e).__name__


def install_model_zip(zip_path):
    """Extract a model zip into Data/models. Returns (ok, msg)."""
    import zipfile
    dest = os.path.join(portable.data_dir(), "models")
    os.makedirs(dest, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():
                target = os.path.normpath(os.path.join(dest, name))
                if not target.startswith(os.path.normpath(dest)):
                    return False, "bad-zip"
            z.extractall(dest)
        return True, "ok"
    except Exception:
        return False, "bad-zip"
