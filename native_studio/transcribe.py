# -*- coding: utf-8 -*-
"""Auto-subtitles: offline whisper.cpp / Vosk if user installed them;
optional ONLINE Gemini using the key halwa saved in the web app config.
Core app never needs any of this. Keys are never logged or echoed."""
import array, base64, glob, hashlib, json, math, os, random, re, shutil
import socket, ssl, subprocess, sys, tempfile, threading, time, wave
import urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from . import core, media, portable

APP_DIR = media.APP_DIR

# Consent copy for the UI: show BEFORE any online transcription. Audio
# leaves the device ONLY after the user agrees; the video never does.
GEMINI_CONSENT_AR = (
    "بموافقتك بس: الصوت المستخرج من الفيديو هيتبعت لجوجل (Gemini) "
    "بمفتاحك عشان يتحول لترجمة. الفيديو نفسه مش بيتبعت، ومفيش حاجة "
    "بتتبعت من غير موافقتك. لو مش موافق، استخدم محرك أوفلاين "
    "(Whisper أو Vosk) والصوت مش هيخرج من جهازك خالص.")
ONLINE_CONSENT_AR = GEMINI_CONSENT_AR


class TranscribeError(Exception):
    """Named ASR failure. .code is a stable machine code (see
    gemini_error_ar); .retryable marks transient failures worth a
    backoff retry; .retry_after is server Retry-After seconds or None.
    Never carries the API key or the raw response body."""
    def __init__(self, code, retryable=False, retry_after=None):
        Exception.__init__(self, code)
        self.code = code
        self.retryable = bool(retryable)
        self.retry_after = retry_after


def _retry_after_seconds(headers):
    try:
        val = headers.get("Retry-After") if headers else None
        return max(0.0, min(60.0, float(val))) if val is not None else None
    except Exception:
        return None


def classify_http_error(status, body=""):
    """(code, retryable) from HTTP status + error BODY. The body is
    what separates a bad key (400 API_KEY_INVALID) from quota
    (429 RESOURCE_EXHAUSTED), a missing model (404), a safety block,
    and a plain bad request (other 400) -- status alone cannot."""
    text = (body or "").lower()
    if ("api_key_invalid" in text or "invalid_api_key" in text
            or "api key not valid" in text or "api key expired" in text
            or "incorrect api key" in text):
        return "key-rejected", False
    if ("resource_exhausted" in text or "rate_limit" in text
            or "quota" in text or status == 429):
        return "quota", True
    if ("model_not_found" in text or "is not found for api version" in text
            or "not supported for generatecontent" in text
            or ("model" in text and "not found" in text) or status == 404):
        return "model", False
    if ("safety" in text or "prohibited_content" in text
            or "blockreason" in text or "blocked" in text):
        return "blocked", False
    if "permission_denied" in text or "permission denied" in text:
        return "permission", False
    if status in (401, 403):
        return "key-rejected", False
    if status == 408:
        return "timeout", True
    if status == 413 or "too large" in text or "payload" in text:
        return "too-big", False
    if status in (500, 502, 503, 504) or status >= 500:
        return "server", True
    if status == 400:
        return "bad-request", False
    return "network", status >= 500


def classify_network_error(exc):
    """(code, retryable) for a non-HTTP failure: timeout and proxy get
    their own codes so the user is told the real fix, not 'no net'."""
    if isinstance(exc, ssl.SSLError):
        return "tls", False
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ssl.SSLError):
        return "tls", False
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return "timeout", True
    msg = ("%s %s" % (type(reason).__name__, reason)).lower()
    if "timed out" in msg or "timeout" in msg:
        return "timeout", True
    if ("proxy" in msg or "tunnel connection failed" in msg
            or "407" in msg):
        return "proxy", False
    if "certificate" in msg or "ssl" in msg:
        return "tls", False
    # DNS / connection reset / refused: usually transient, retry.
    return "network", True


def _http_error_to_transcribe(exc):
    """Read the error body (bounded) and classify. Body is used for
    classification only -- never logged, echoed, or stored."""
    body = ""
    try:
        body = exc.read(65536).decode("utf-8", "replace")
    except Exception:
        body = ""
    code, retryable = classify_http_error(exc.code, body)
    return TranscribeError(code, retryable,
                           _retry_after_seconds(getattr(exc, "headers", None)))


def _open_url(req, timeout=180, context=None):
    """urlopen with EXPLICIT proxy handling: HTTPS_PROXY / HTTP_PROXY
    (and lowercase) from the environment are honoured via an explicit
    ProxyHandler instead of relying on urllib defaults, which differ
    across frozen builds. No proxy env -> plain urlopen (mockable)."""
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        proxies = {}
    proxies = dict((k, v) for k, v in proxies.items()
                   if k in ("http", "https") and v)
    if proxies:
        handlers = [urllib.request.ProxyHandler(proxies)]
        if context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=context))
        opener = urllib.request.build_opener(*handlers)
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout, context=context)


def _with_retries(fn, sleep=None, rng=None, max_retries=2, base_delay=1.0):
    """Run fn(); on a retryable TranscribeError wait exponential
    backoff with full jitter (Retry-After wins, capped in the parser)
    and retry up to max_retries times. sleep/rng injectable for tests
    so no test ever really waits."""
    sleep = sleep or time.sleep
    rng = rng or random.random
    attempt = 0
    while True:
        try:
            return fn()
        except TranscribeError as e:
            if not e.retryable or attempt >= max_retries:
                raise
            if e.retry_after is not None:
                delay = e.retry_after
            else:
                delay = rng() * min(30.0, base_delay * (2 ** attempt))
            sleep(delay)
            attempt += 1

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

def whisper_threads(cpu_count=None):
    """Lite default: use the machine, but never swamp a 2GB Win7 box."""
    n = cpu_count or os.cpu_count() or 2
    return max(1, min(4, n))


def _whisper_model_rank(path, quality="lite"):
    """Quantized (q5/q8) models first -- same accuracy class, far less
    RAM. 'lite' (default) then prefers the smallest; 'best' largest."""
    name = os.path.basename(path).lower()
    quant = 0 if ("-q5" in name or "-q8" in name or "_q5" in name) else 1
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    return (quant, size if quality != "best" else -size)


def find_whisper_model(quality="lite"):
    # Ignore partial/corrupt leftovers: .part files never match, and a
    # real ggml model is tens of MB (tiny is 31MB), so tiny stubs from
    # an interrupted download must not look "installed".
    models = sorted(glob.glob(os.path.join(portable.data_dir(), "models", "ggml*.bin")))
    models += sorted(glob.glob(os.path.join(APP_DIR, "models", "ggml*.bin")))
    usable = []
    for m in models:
        try:
            if os.path.getsize(m) >= 10 * 1024 * 1024:
                usable.append(m)
        except OSError:
            continue
    if not usable:
        return None
    usable.sort(key=lambda p: _whisper_model_rank(p, quality))
    return usable[0]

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


def transcribe_whisper(video, language="auto", use_cache=True):
    if use_cache:
        cached = cache_get(video, "whisper", language)
        if cached:
            return cached, "ok"
    exe, model = find_whisper(), find_whisper_model()
    if not exe or not model: return None, "whisper-not-installed"
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
        wav = os.path.join(tmp, "audio.wav")
        if not media.extract_wav16k(video, wav): return None, "ffmpeg-needed"
        out_base = os.path.join(tmp, "out")
        cmd = [exe, "-m", model, "-f", wav, "-osrt", "-of", out_base, "-l", language, "-t", str(whisper_threads())]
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
            cues, _issues = validate_cues(core.parse_srt(f.read()))
            cues = core.organize_cues(cues)
        if use_cache:
            cache_put(video, "whisper", language, cues)
        return cues, "ok"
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


def _saved_api_key(name):
    """Saved BYO key for a provider ('gemini', 'groq', ...): DPAPI
    field first, plaintext field off Windows. '' when none saved."""
    paths = [key_config_path()]
    appdata = os.environ.get("APPDATA")
    if appdata: paths.append(os.path.join(appdata, "FrameStudio", "config.json"))
    paths.append(os.path.expanduser("~/.config/FrameStudio/config.json"))
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            enc = d.get(name + "_api_key_dpapi")
            if enc:
                raw = _dpapi(base64.b64decode(enc), protect=False)
                if raw:
                    return raw.decode("utf-8").strip()
            key = (d.get(name + "_api_key")
                   or (d.get("api_key") if name == "gemini" else "")
                   or "").strip()
            if key: return key
        except Exception:
            continue
    return ""

def saved_gemini_key():
    return _saved_api_key("gemini")

def key_config_path():
    # Portable: key lives in Data/ beside settings. Warned in UI/README:
    # never share the Data folder (Telegram tdata lesson).
    return os.path.join(portable.data_dir(), "config.json")

def _atomic_write_json(path, data):
    """Write JSON via temp file in the SAME folder + os.replace, so a
    crash/power cut mid-save can never leave a half-written config
    (and a lost key). Temp is removed on any failure."""
    folder = os.path.dirname(path) or "."
    if not os.path.isdir(folder):
        os.makedirs(folder)
    fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            try: os.fsync(f.fileno())
            except Exception: pass
        try: os.chmod(tmp, 0o600)
        except Exception: pass
        os.replace(tmp, path)
    except Exception:
        try: os.remove(tmp)
        except OSError: pass
        raise

def _save_api_key(name, key):
    """Save the user's own key on their device only, atomically.
    DPAPI-encrypted on Windows; plaintext (chmod 600) elsewhere.
    Other providers' keys/settings in the same file are preserved.
    Never logged/echoed."""
    key = (key or "").strip()
    if not key: return False
    path = key_config_path()
    try:
        d = {}
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f: d = json.load(f)
                if not isinstance(d, dict): d = {}
            except Exception:
                # Corrupt config: keep it as .bak instead of silently
                # wiping whatever settings it held, then start fresh.
                try: os.replace(path, path + ".bak")
                except OSError: pass
                d = {}
        enc = _dpapi(key.encode("utf-8"), protect=True)
        if enc:
            d[name + "_api_key_dpapi"] = base64.b64encode(enc).decode("ascii")
            d.pop(name + "_api_key", None)
            if name == "gemini": d.pop("api_key", None)
        else:
            # Non-Windows: plaintext in Data/config.json (chmod 600).
            # UI/README warn: never share the Data folder.
            d[name + "_api_key"] = key
            d.pop(name + "_api_key_dpapi", None)
        _atomic_write_json(path, d)
        return True
    except Exception:
        return False

def save_gemini_key(key):
    return _save_api_key("gemini", key)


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
        "timeout": "الاتصال طول أوي وخلص وقته. النت بطيء أو الخدمة مشغولة — جرّب تاني، أو قسّم الفيديو، أو جرّب أوفلاين.",
        "proxy": "مشكلة في البروكسي المضبوط على الجهاز (HTTPS_PROXY). راجع إعدادات البروكسي أو شيله وجرّب تاني.",
        "server": "الخدمة نفسها فيها عطل مؤقت دلوقتي. استنى شوية وجرّب تاني أو جرّب أوفلاين.",
        "blocked": "الخدمة رفضت المحتوى ده (فلتر أمان). جرّب محرك أوفلاين للفيديو ده.",
        "permission": "المفتاح موجود بس مش مسموح له يستخدم الخدمة دي. فعّل الـ API للمفتاح أو اعمل مفتاح جديد.",
        "bad-request": "الطلب اترفض قبل ما يتسمع. جرّب تاني، ولو اتكررت جرّب محرك أوفلاين.",
        "too-big": "الصوت أكبر من الحد المسموح للخدمة. جرّب فيديو أقصر أو محرك أوفلاين.",
        "sha-mismatch": "الملف المنزّل مش مطابق لبصمته — ممكن يكون ناقص أو متغيّر. نزّله من جديد.",
        "bad-zip": "ملف النموذج ده مش سليم أو مش نموذج معروف. اتأكد من الملف وجرّب تاني.",
        "zip-too-big": "ملف النموذج أكبر من الحد الآمن للفك. اتأكد إنه النموذج الصح.",
    }.get(code, "حصلت مشكلة في السماع (%s). جرّب تاني أو محرك تاني." % code)

# NOTE (researched 2027-01-01): Google DOES now offer dedicated
# transcription models (gemini-3.5-transcribe, gemini-transcribe-1)
# on the same Gemini API key, but through the Interactions API --
# a different request/response contract (transcription_config,
# word_info offsets) from generateContent, with reported early-stop
# transcripts. The exact REST shape was NOT verified against the
# official guide + a live key, so no adapter is faked here: the
# prompt-driven generateContent path below stays until that contract
# is verified live. See report; do not guess the wire format.
def _gemini_call_once(model, prompt, key, audio_b64=None):
    parts = [{"text": prompt}]
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/wav", "data": audio_b64}})
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"responseMimeType": "application/json"}}).encode("utf-8")
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
        data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with _open_url(req, timeout=180, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _http_error_to_transcribe(e)
    except TranscribeError:
        raise
    except Exception as e:
        code, retryable = classify_network_error(e)
        raise TranscribeError(code, retryable)
    # HTTP 200 can still be a safety block: no candidates, or a
    # promptFeedback/finishReason block. Name it, don't call it network.
    feedback = data.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        raise TranscribeError("blocked")
    candidates = data.get("candidates") or []
    if not candidates:
        raise TranscribeError("parse_error")
    cand = candidates[0] or {}
    if str(cand.get("finishReason") or "").upper() in (
            "SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise TranscribeError("blocked")
    parts_out = ((cand.get("content") or {}).get("parts")) or []
    text = "".join(p.get("text") or "" for p in parts_out
                   if isinstance(p, dict))
    if not text:
        raise TranscribeError("parse_error")
    return text

def _gemini_call(model, prompt, key, audio_b64=None, sleep=None, rng=None):
    """One Gemini call with backoff retries on 429/5xx/timeout/network.
    Raises TranscribeError with a named code on final failure."""
    return _with_retries(
        lambda: _gemini_call_once(model, prompt, key, audio_b64),
        sleep=sleep, rng=rng)

def test_gemini_key(key=None, sleep=None, rng=None):
    """(ok, error_code). Tiny call, no audio, key never logged."""
    key = key or saved_gemini_key()
    if not key:
        return False, "no-key"
    try:
        _gemini_call(GEMINI_MODELS[0], 'Reply with JSON {"ok": true}', key,
                     sleep=sleep, rng=rng)
        return True, None
    except TranscribeError as e:
        return False, e.code
    except Exception:
        return False, "network"

def transcribe_gemini(video, duration, language="auto", progress=None,
                      sleep=None, rng=None, workers=3, use_cache=True):
    if use_cache:
        cached = cache_get(video, "gemini", language)
        if cached:
            return cached, "ok"
    key = saved_gemini_key()
    if not key: return None, "no-key"
    if not media.ffmpeg(): return None, "ffmpeg-needed"
    if not duration:
        duration = media.probe_duration(video)
    if not duration:
        return None, "duration-unknown"  # never silently take 120s only
    chunk, overlap = 120.0, 2.0
    step = chunk - overlap
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
        cues, msg = _transcribe_gemini_chunks(
            video, duration, language, progress, key, tmp, chunk, step,
            sleep, rng, workers=workers)
    finally:
        _cleanup_tmp(tmp)
    if cues and use_cache:
        cache_put(video, "gemini", language, cues)
    return cues, msg


def _gemini_chunk_cues(start, chunk, language, key, audio,
                       sleep=None, rng=None):
    """One chunk: (cues, error_code). Lite model first (GEMINI_MODELS
    order); quota/model/server fall through to the next model."""
    lang = _LANG_PROMPT.get(language, _LANG_PROMPT["auto"])
    last_err = None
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
                raw = _gemini_call(model, prompt, key, audio,
                                   sleep=sleep, rng=rng)
            except TranscribeError as e:
                if e.code in ("model", "quota", "server"):
                    last_err = e.code
                    break
                return None, e.code
            except Exception:
                return None, "network"
            got, err = parse_gemini_text(raw, start, chunk)
            if err is None:
                return got, None
            last_err = err
    return None, last_err or "parse_error"


def _transcribe_gemini_chunks(video, duration, language, progress, key,
                              tmp, chunk, step, sleep=None, rng=None,
                              workers=3):
    """Extract sequentially (cheap, disk-bound), skip silent chunks
    without uploading, transcribe up to `workers` chunks in parallel
    (cap 3: quota-friendly), merge in chunk order. On error the
    earliest chunk's named code wins. progress(done, total) is
    called from worker threads as chunks finish."""
    starts = []
    t = 0.0
    while t < duration:
        starts.append(t)
        t += step
    jobs = []  # (index, start, audio_b64 or None for silent)
    for si, start in enumerate(starts):
        wav = os.path.join(tmp, "c%d.wav" % si)
        if not media.extract_wav16k(video, wav, start, chunk):
            return None, "ffmpeg-failed"
        if is_silent_wav(wav):
            jobs.append((si, start, None))
        else:
            with open(wav, "rb") as f:
                jobs.append((si, start,
                             base64.b64encode(f.read()).decode("ascii")))
    results = [None] * len(jobs)
    done = [0]
    lock = threading.Lock()

    def run(job):
        si, start, audio = job
        if audio is None:
            result = ([], None)  # silent: no upload, no cues
        else:
            result = _gemini_chunk_cues(start, chunk, language, key,
                                        audio, sleep, rng)
        results[si] = result
        with lock:
            done[0] += 1
            finished = done[0]
        if progress:
            progress(finished, len(jobs))

    workers = max(1, min(3, workers or 1, len(jobs) or 1))
    if workers == 1:
        for job in jobs:
            run(job)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(run, jobs))
    cues = []
    for got, err in results:
        if err is not None:
            return None, err
        cues.extend(got)
    cues = dedupe_cues(cues)
    if not cues: return None, "no-speech"
    cues, _issues = validate_cues(cues, duration)
    return core.organize_cues(cues), "ok"


# ---- Tour S/A: silence gate, result cache, consent, validation ----
# Amanda's engine order: online best first, offline pack next, the
# TinyASR experiment only if it earns it, Vosk as last fallback.
ENGINE_ORDER = ["gemini", "whisper", "tinyasr", "vosk"]
ENGINE_QUALITY_AR = {"gemini": "أفضل", "groq": "أفضل",
                     "whisper": "متوازن", "tinyasr": "مسودة سريعة",
                     "vosk": "مسودة سريعة"}
# TinyASR is an EXPERIMENT, not an engine yet. Kill it (do not ship)
# if any of these fail on Egyptian-dialect fixtures -- no exceptions
# for "it demos well": WER, timestamp drift, silence hallucination,
# RAM on the 2GB target, or it does not run on Win7 at all.
TINYASR_KILL_CRITERIA = {
    "egyptian_wer_max": 0.25,        # >25% WER on ar-EG fixtures: kill
    "timestamp_drift_max_s": 1.5,    # cue drift vs reference: kill
    "silence_hallucination": False,  # invents speech on silence: kill
    "ram_max_mb": 800,               # on 2GB Win7 target: kill
    "win7_must_run": True,           # no Win7 build: kill
}
TINYASR_ENABLED = False  # until every criterion above is measured green


def engine_label_ar(engine):
    q = ENGINE_QUALITY_AR.get(engine, "")
    return ("%s (%s)" % (engine, q)) if q else engine


def available_engines():
    """Engines usable right now, in ENGINE_ORDER. TinyASR is listed
    only when TINYASR_ENABLED (kill criteria measured green)."""
    status = offline_status()
    ready = {"gemini": bool(saved_gemini_key()),
             "whisper": bool(status["whisper"] and status["whisper_model"]),
             "tinyasr": bool(TINYASR_ENABLED),
             "vosk": bool(status["vosk_model"])}
    return [e for e in ENGINE_ORDER if ready.get(e)]


def wav_levels(path):
    """(rms, peak) normalised 0..1 for a 16-bit WAV, or None if the
    file cannot be parsed (caller must then NOT skip it)."""
    try:
        with wave.open(path, "rb") as w:
            if w.getsampwidth() != 2:
                return None
            channels = max(1, w.getnchannels())
            total_sq, peak, count = 0.0, 0, 0
            while True:
                frames = w.readframes(16000)
                if not frames:
                    break
                samples = array.array("h")
                samples.frombytes(frames[:len(frames) // 2 * 2])
                if sys.byteorder == "big":
                    samples.byteswap()
                for s in samples[::channels]:
                    total_sq += float(s) * float(s)
                    if abs(s) > peak:
                        peak = abs(s)
                    count += 1
            if not count:
                return (0.0, 0.0)
            return (math.sqrt(total_sq / count) / 32768.0,
                    peak / 32768.0)
    except Exception:
        return None


def is_silent_wav(path, rms_max=0.003, peak_max=0.02):
    """Energy gate before upload: True only for near-digital silence
    (RMS below about -50 dBFS). Quiet speech passes; unparseable
    audio is never skipped."""
    levels = wav_levels(path)
    if levels is None:
        return False
    rms, peak = levels
    return rms < rms_max and peak < peak_max


def validate_cues(cues, duration=None):
    """(fixed_cues, issue_codes): sort, clamp to [0, duration], repair
    end<=start, enforce non-decreasing starts, trim overlaps into the
    next cue. Never invents text; drops only empty cues."""
    issues = []
    fixed = []
    for c in sorted(cues or [], key=lambda x: (x.start, x.end)):
        text = " ".join(str(c.text or "").split()).strip()
        if not text:
            issues.append("empty-dropped")
            continue
        start, end = float(c.start), float(c.end)
        if start < 0:
            start = 0.0; issues.append("clamped-start")
        if duration and end > duration:
            end = float(duration); issues.append("clamped-end")
        if duration and start > duration:
            start = float(duration); issues.append("clamped-start")
        if end <= start:
            end = start + 0.5; issues.append("repaired-end")
            if duration and end > duration:
                end = float(duration)
                if end <= start:
                    start = max(0.0, end - 0.5)
        fixed.append(core.Cue(start, end, text))
    for i in range(1, len(fixed)):
        if fixed[i].start < fixed[i - 1].start:
            fixed[i].start = fixed[i - 1].start
            issues.append("repaired-order")
        if fixed[i - 1].end > fixed[i].start:
            fixed[i - 1].end = max(fixed[i - 1].start + 0.1,
                                   fixed[i].start)
            issues.append("trimmed-overlap")
    return fixed, issues


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _cache_path(video, engine, language):
    try:
        digest = file_sha256(video)
    except OSError:
        return None
    key = hashlib.sha256(("%s|%s|%s" % (digest, engine, language))
                         .encode("utf-8")).hexdigest()
    return os.path.join(portable.data_dir(), "cache",
                        "asr-%s.json" % key)


def cache_get(video, engine, language="auto"):
    """Cached cues for this exact file+engine+language, or None.
    Transcript text lives in Data/cache -- clear_cache() wipes it."""
    path = _cache_path(video, engine, language)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        cues = [core.Cue(float(c["start"]), float(c["end"]), c["text"])
                for c in data.get("cues") or []]
        cues, _issues = validate_cues(cues)
        return cues or None
    except Exception:
        return None


def cache_put(video, engine, language, cues):
    path = _cache_path(video, engine, language)
    if not path or not cues:
        return False
    try:
        _atomic_write_json(path, {
            "engine": engine, "language": language,
            "cues": [c.to_dict() for c in cues]})
        return True
    except Exception:
        return False


def clear_cache():
    folder = os.path.join(portable.data_dir(), "cache")
    removed = 0
    for p in glob.glob(os.path.join(folder, "asr-*.json")):
        try:
            os.remove(p); removed += 1
        except OSError:
            pass
    return removed


def _consent_path():
    return os.path.join(portable.data_dir(), "consent.json")


def video_consent_key(video):
    """Consent is per project file: path+size+mtime. Replacing or
    editing the file changes the key, so consent is asked again."""
    try:
        st = os.stat(video)
        ident = "%s|%d|%d" % (os.path.abspath(video), st.st_size,
                               int(st.st_mtime))
    except OSError:
        ident = os.path.abspath(str(video))
    return hashlib.sha256(ident.encode("utf-8")).hexdigest()


def _load_consents():
    try:
        with open(_consent_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def has_consent(video, engine):
    entry = _load_consents().get(video_consent_key(video)) or {}
    return bool(entry.get(engine))


def remember_consent(video, engine):
    data = _load_consents()
    entry = data.get(video_consent_key(video)) or {}
    entry[engine] = int(time.time())
    data[video_consent_key(video)] = entry
    try:
        _atomic_write_json(_consent_path(), data)
        return True
    except Exception:
        return False


def forget_consent(video=None, engine=None):
    data = _load_consents()
    if video is None:
        data = {}
    elif engine is None:
        data.pop(video_consent_key(video), None)
    else:
        entry = data.get(video_consent_key(video)) or {}
        entry.pop(engine, None)
        data[video_consent_key(video)] = entry
    try:
        _atomic_write_json(_consent_path(), data)
        return True
    except Exception:
        return False


def check_pack(manifest, root=None):
    """Pack manifest checker. manifest: {"name":..., "files":
    [{"path": rel, "sha256": hex, "size": bytes}, ...]}.
    Returns {"status": "green"/"red", "name":..., "files":
    [{"path","ok","reason"}]} -- green only if every file exists
    with matching size and SHA-256."""
    root = root or os.path.join(portable.data_dir(), "models")
    results = []
    for entry in (manifest or {}).get("files") or []:
        rel = _zip_entry_relpath(entry.get("path") or "")
        if rel is None:
            results.append({"path": entry.get("path"), "ok": False,
                            "reason": "bad-path"})
            continue
        path = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(path):
            # A .part beside it means a resumable partial download.
            reason = "partial" if os.path.isfile(path + ".part") \
                else "missing"
            results.append({"path": rel, "ok": False, "reason": reason})
            continue
        if entry.get("size") and os.path.getsize(path) != entry["size"]:
            results.append({"path": rel, "ok": False, "reason": "size"})
            continue
        if entry.get("sha256") and \
                file_sha256(path) != entry["sha256"].lower():
            results.append({"path": rel, "ok": False, "reason": "sha"})
            continue
        results.append({"path": rel, "ok": True, "reason": "ok"})
    green = bool(results) and all(r["ok"] for r in results)
    return {"status": "green" if green else "red",
            "name": (manifest or {}).get("name", ""),
            "files": results}


def uninstall_pack(manifest, root=None):
    """Remove ONLY the files a manifest lists (plus their .part).
    Paths are re-validated, so a hostile manifest cannot delete
    outside the pack root. Returns count removed."""
    root = root or os.path.join(portable.data_dir(), "models")
    removed = 0
    for entry in (manifest or {}).get("files") or []:
        rel = _zip_entry_relpath(entry.get("path") or "")
        if rel is None:
            continue
        for suffix in ("", ".part"):
            path = os.path.join(root, *rel.split("/")) + suffix
            try:
                os.remove(path); removed += 1
            except OSError:
                pass
    return removed


MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024   # models are <= ~350MB
MAX_ZIP_ENTRIES = 20000
MAX_ZIP_TOTAL_BYTES = 4 * 1024 * 1024 * 1024  # extracted Vosk < this
MAX_ZIP_RATIO = 100                           # zip-bomb guard
MAX_ZIP_RATIO_MIN_BYTES = 100 * 1024 * 1024   # ratio only above this


def download_model(url, dest, progress=None, sha256=None,
                   max_bytes=MAX_DOWNLOAD_BYTES, resume=True):
    """Atomic stream download: writes dest+'.part', verifies size cap
    and SHA-256 when given, then renames. An existing .part RESUMES
    via Range (kept on network failure; deleted on sha-mismatch /
    too-big, where the prefix cannot be trusted). A partial file
    never looks installed. Proxy env honoured. (ok, msg)"""
    part = dest + ".part"
    existing = 0
    if resume and os.path.isfile(part):
        try:
            existing = os.path.getsize(part)
        except OSError:
            existing = 0
    try:
        folder = os.path.dirname(dest)
        if folder:
            os.makedirs(folder, exist_ok=True)
        headers = {"User-Agent": "FrameStudio"}
        if existing:
            headers["Range"] = "bytes=%d-" % existing
        req = urllib.request.Request(url, headers=headers)
        h = hashlib.sha256(); done = 0
        if existing:
            with open(part, "rb") as f:
                while True:
                    chunk = f.read(1 << 18)
                    if not chunk:
                        break
                    h.update(chunk)
            done = existing
        with _open_url(req, timeout=60) as r:
            status = getattr(r, "status", 200) or 200
            if existing and status != 206:
                # Server ignored Range: restart cleanly, never append
                # a second copy onto the prefix.
                existing = 0; done = 0; h = hashlib.sha256()
            remaining = int(r.headers.get("Content-Length") or 0)
            total = done + remaining if remaining else 0
            if max_bytes and total > max_bytes:
                raise TranscribeError("too-big")
            with open(part, "ab" if existing else "wb") as f:
                while True:
                    chunk = r.read(1 << 18)
                    if not chunk:
                        break
                    done += len(chunk)
                    if max_bytes and done > max_bytes:
                        raise TranscribeError("too-big")
                    f.write(chunk); h.update(chunk)
                    if progress and total:
                        progress(done / float(total))
        if total and done != total:
            raise IOError("short download %d/%d" % (done, total))
        if sha256 and h.hexdigest() != sha256:
            _cleanup_tmp(part)
            return False, "sha-mismatch"
        os.replace(part, dest)
        return True, "ok"
    except TranscribeError as e:
        _cleanup_tmp(part)
        return False, e.code
    except urllib.error.HTTPError as e:
        if e.code == 416 and existing:
            _cleanup_tmp(part)  # stale .part beyond EOF: start over
            return download_model(url, dest, progress, sha256,
                                  max_bytes, resume=False)
        return False, classify_http_error(e.code)[0]
    except Exception as e:
        # Keep .part: next call resumes instead of restarting a
        # 318MB model download from zero on flaky net.
        code, _retry = classify_network_error(e)
        return False, code if code in ("timeout", "proxy", "tls") \
            else "network: %s" % type(e).__name__


def _zip_entry_relpath(name):
    """Safe relative path for a zip entry, or None to reject: absolute
    paths, drive letters, '..' (either slash), empty names."""
    name = (name or "").replace("\\", "/")
    if not name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


def _verify_zip_sha256sums(z, entries):
    """If the zip carries SHA256SUMS.txt, every listed file must be
    present in the zip and hash-match; a mismatch/missing entry
    rejects the whole pack BEFORE anything is extracted.
    Returns True (ok or no sums file) / False (reject)."""
    sums = [rel for rel in entries
            if os.path.basename(rel).lower() == "sha256sums.txt"]
    if not sums:
        return True
    for sums_rel in sums:
        base = os.path.dirname(sums_rel)
        try:
            raw = z.read(entries[sums_rel]).decode("utf-8", "replace")
        except Exception:
            return False
        listed = 0
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
            if not m:
                return False  # unparseable sums = do not trust pack
            want, rel = m.group(1).lower(), m.group(2).strip()
            rel = _zip_entry_relpath(rel)
            if rel is None:
                return False
            cand = rel if rel in entries else (
                (base + "/" + rel) if base else rel)
            if cand not in entries:
                return False
            h = hashlib.sha256()
            try:
                with z.open(entries[cand]) as f:
                    while True:
                        chunk = f.read(1 << 18)
                        if not chunk:
                            break
                        h.update(chunk)
            except Exception:
                return False
            if h.hexdigest() != want:
                return False
            listed += 1
        if not listed:
            return False
    return True


def install_model_zip(zip_path):
    """Extract a model zip into Data/models. Returns (ok, msg).
    Hardened: zip-slip (incl. sibling-prefix and backslash tricks),
    symlink entries, entry/total-size/ratio caps, SHA256SUMS.txt
    verification when present, and staged extraction so a bad pack
    never leaves a half-installed model behind."""
    import zipfile
    dest = os.path.join(portable.data_dir(), "models")
    os.makedirs(dest, exist_ok=True)
    dest_abs = os.path.normpath(dest)
    staging = None
    try:
        with zipfile.ZipFile(zip_path) as z:
            infos = z.infolist()
            if not infos or len(infos) > MAX_ZIP_ENTRIES:
                return False, "bad-zip" if not infos else "zip-too-big"
            entries = {}       # safe relpath -> ZipInfo (files only)
            total = 0
            for info in infos:
                if info.is_dir():
                    if _zip_entry_relpath(info.filename) is None:
                        return False, "bad-zip"
                    continue
                # Unix symlink entry: never materialise as a link.
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    return False, "bad-zip"
                rel = _zip_entry_relpath(info.filename)
                if rel is None:
                    return False, "bad-zip"
                target = os.path.normpath(os.path.join(dest_abs, rel))
                if target != dest_abs and not target.startswith(
                        dest_abs + os.sep):
                    return False, "bad-zip"
                total += info.file_size
                if total > MAX_ZIP_TOTAL_BYTES:
                    return False, "zip-too-big"
                entries[rel] = info
            if not entries:
                return False, "bad-zip"
            try:
                zip_size = os.path.getsize(zip_path)
            except OSError:
                zip_size = 0
            if (zip_size and total > MAX_ZIP_RATIO_MIN_BYTES
                    and total > MAX_ZIP_RATIO * zip_size):
                return False, "zip-too-big"
            if not _verify_zip_sha256sums(z, entries):
                return False, "sha-mismatch"
            # Stage inside dest (same volume -> os.replace works),
            # streaming each file (CRC checked by zipfile on read).
            staging = tempfile.mkdtemp(prefix=".install-", dir=dest)
            for rel, info in entries.items():
                out = os.path.join(staging, *rel.split("/"))
                folder = os.path.dirname(out)
                if folder:
                    os.makedirs(folder, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 18)
            for rel in entries:
                out = os.path.join(dest, *rel.split("/"))
                folder = os.path.dirname(out)
                if folder:
                    os.makedirs(folder, exist_ok=True)
                os.replace(os.path.join(staging, *rel.split("/")), out)
        return True, "ok"
    except Exception:
        return False, "bad-zip"
    finally:
        if staging:
            shutil.rmtree(staging, ignore_errors=True)
