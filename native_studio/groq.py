# -*- coding: utf-8 -*-
"""Optional ONLINE Groq Whisper (BYO key): OpenAI-compatible
POST https://api.groq.com/openai/v1/audio/transcriptions, multipart,
model whisper-large-v3-turbo, verbose_json segment timestamps.
Stdlib only. Key saved separately from Gemini's (DPAPI on Windows,
atomic config write -- see transcribe._save_api_key). Audio leaves
the device ONLY with the user's consent (GROQ_CONSENT_AR for the UI);
the video never does. Keys are never logged or echoed."""
import json, os, tempfile, urllib.error, urllib.request, uuid

from . import core, media, portable, transcribe as tr

GROQ_MODEL = "whisper-large-v3-turbo"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

GROQ_CONSENT_AR = (
    "بموافقتك بس: الصوت المستخرج من الفيديو هيتبعت لـ Groq (Whisper) "
    "بمفتاحك عشان يتحول لترجمة. الفيديو نفسه مش بيتبعت، ومفيش حاجة "
    "بتتبعت من غير موافقتك. لو مش موافق، استخدم محرك أوفلاين "
    "(Whisper أو Vosk) والصوت مش هيخرج من جهازك خالص.")


def saved_groq_key():
    return tr._saved_api_key("groq")


def save_groq_key(key):
    """Save the Groq key separately from Gemini's, same protections."""
    return tr._save_api_key("groq", key)


def groq_error_ar(code):
    if code == "no-key":
        return "مفيش مفتاح Groq محفوظ. الصقه في إعدادات المفتاح الأول."
    if code == "quota":
        return "حصة Groq خلصت دلوقتي. استنى شوية أو جرّب أوفلاين."
    if code == "model":
        return "نموذج Whisper على Groq مش متاح دلوقتي. جرّب تاني بعد شوية."
    if code == "network":
        return "مفيش اتصال بـ Groq. اتأكد من النت وجرّب تاني."
    return tr.gemini_error_ar(code)


def _multipart_body(fields, filename, audio):
    """(body_bytes, content_type). fields: [(name, value), ...]"""
    boundary = "----FrameStudio" + uuid.uuid4().hex
    out = []
    for name, value in fields:
        out.append(("--%s\r\nContent-Disposition: form-data; "
                    "name=\"%s\"\r\n\r\n%s\r\n"
                    % (boundary, name, value)).encode("utf-8"))
    out.append(("--%s\r\nContent-Disposition: form-data; name=\"file\"; "
                "filename=\"%s\"\r\nContent-Type: audio/wav\r\n\r\n"
                % (boundary, filename)).encode("utf-8"))
    out.append(audio)
    out.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
    return b"".join(out), "multipart/form-data; boundary=" + boundary


def _groq_call_once(audio, key, language="auto"):
    fields = [("model", GROQ_MODEL),
              ("response_format", "verbose_json"),
              ("timestamp_granularities[]", "segment"),
              ("temperature", "0")]
    if language in ("ar", "en"):
        fields.append(("language", language))
    if language == "ar":
        fields.append(("prompt", "كلام بالعربي، غالبًا لهجة مصرية."))
    body, ctype = _multipart_body(fields, "audio.wav", audio)
    req = urllib.request.Request(
        GROQ_URL, data=body,
        headers={"Content-Type": ctype,
                 "Authorization": "Bearer " + key})
    try:
        with tr._open_url(req, timeout=300,
                          context=tr._ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise tr._http_error_to_transcribe(e)
    except tr.TranscribeError:
        raise
    except Exception as e:
        code, retryable = tr.classify_network_error(e)
        raise tr.TranscribeError(code, retryable)


def _groq_call(audio, key, language="auto", sleep=None, rng=None):
    """One Groq call with backoff retries on 429/5xx/timeout/network.
    Raises tr.TranscribeError with a named code on final failure."""
    return tr._with_retries(
        lambda: _groq_call_once(audio, key, language),
        sleep=sleep, rng=rng)


def parse_groq_response(data, offset=0.0, chunk_dur=None):
    """(cues, error_code). verbose_json segments -> cues, clamped to
    the chunk. Empty segments + empty text = no speech (valid empty).
    Text without segments falls back to one cue over the chunk."""
    if not isinstance(data, dict):
        return None, "parse_error"
    cues = []
    for seg in data.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        text = " ".join(str(seg.get("text") or "").split()).strip()
        start = tr.parse_seconds(seg.get("start"))
        end = tr.parse_seconds(seg.get("end"))
        if not text or start is None:
            continue
        start = max(0.0, start)
        if end is None or end <= start:
            end = start + 1.0
        if chunk_dur:
            start = min(start, float(chunk_dur))
            end = min(end, float(chunk_dur))
        if end <= start:
            continue
        cues.append(core.Cue(offset + start, offset + end, text))
    if cues:
        cues.sort(key=lambda c: (c.start, c.end))
        return cues, None
    text = " ".join(str(data.get("text") or "").split()).strip()
    if text:
        dur = float(chunk_dur) if chunk_dur else 1.0
        return [core.Cue(offset, offset + dur, text)], None
    return [], None


def test_groq_key(key=None, sleep=None, rng=None):
    """(ok, error_code). GET /models, no audio, key never logged."""
    key = key or saved_groq_key()
    if not key:
        return False, "no-key"

    def once():
        req = urllib.request.Request(
            GROQ_MODELS_URL,
            headers={"Authorization": "Bearer " + key})
        try:
            with tr._open_url(req, timeout=60,
                              context=tr._ssl_context()) as resp:
                resp.read()
        except urllib.error.HTTPError as e:
            raise tr._http_error_to_transcribe(e)
        except tr.TranscribeError:
            raise
        except Exception as e:
            code, retryable = tr.classify_network_error(e)
            raise tr.TranscribeError(code, retryable)

    try:
        tr._with_retries(once, sleep=sleep, rng=rng)
        return True, None
    except tr.TranscribeError as e:
        return False, e.code
    except Exception:
        return False, "network"


def transcribe_groq(video, duration, language="auto", progress=None,
                    sleep=None, rng=None, use_cache=True):
    """(cues, msg) like transcribe_gemini. 600s WAV chunks stay under
    Groq's 25MB free-tier upload cap (16kHz mono 16-bit = 32KB/s,
    600s ~= 19MB). Silent chunks are not uploaded. Temp audio
    always deleted."""
    if use_cache:
        cached = tr.cache_get(video, "groq", language)
        if cached:
            return cached, "ok"
    key = saved_groq_key()
    if not key:
        return None, "no-key"
    if not media.ffmpeg():
        return None, "ffmpeg-needed"
    if not duration:
        duration = media.probe_duration(video)
    if not duration:
        return None, "duration-unknown"  # never silently truncate
    chunk, overlap = 600.0, 2.0
    step = chunk - overlap
    starts = []
    t = 0.0
    while t < duration:
        starts.append(t)
        t += step
    tmp = tempfile.mkdtemp(
        prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
        cues = []
        for si, start in enumerate(starts):
            wav = os.path.join(tmp, "c%d.wav" % si)
            if not media.extract_wav16k(video, wav, start, chunk):
                return None, "ffmpeg-failed"
            if tr.is_silent_wav(wav):
                if progress:
                    progress(si + 1, len(starts))
                continue  # silence: no upload, no cues
            with open(wav, "rb") as f:
                audio = f.read()
            try:
                data = _groq_call(audio, key, language,
                                  sleep=sleep, rng=rng)
            except tr.TranscribeError as e:
                return None, e.code
            got, err = parse_groq_response(data, start, chunk)
            if err is not None:
                return None, err
            cues.extend(got)
            if progress:
                progress(si + 1, len(starts))
        cues = tr.dedupe_cues(cues)
        if not cues:
            return None, "no-speech"
        cues, _issues = tr.validate_cues(cues, duration)
        cues = core.organize_cues(cues)
        if use_cache:
            tr.cache_put(video, "groq", language, cues)
        return cues, "ok"
    finally:
        tr._cleanup_tmp(tmp)
