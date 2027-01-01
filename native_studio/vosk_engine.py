# -*- coding: utf-8 -*-
"""Vosk offline ASR via ctypes on bundled libvosk.dll (Win7-clean:
subsystem 5.2, msvcrt only). No cffi/requests/tqdm dependencies.
Model lives in Data/models (never in main zip), downloaded/imported
by the user with size shown first."""
import ctypes, glob, json, os, shutil, sys
from . import core, media, portable

VOSK_MODEL = {
    "name": "vosk-model-ar-mgb2-0.4",
    "url": "https://alphacephei.com/vosk/models/vosk-model-ar-mgb2-0.4.zip",
    "size_mb": 318,
    "sha256": "357469ae1bb4d7a3810c9cd6b86d33bc135898dfc134e6df8bc2ddd28c5fe77a",
    "label": "عربي مصري (Vosk ar-mgb2)",
}


def find_libvosk():
    names = ["libvosk.dll", "libvosk.so"]
    roots = [os.path.join(media.APP_DIR, "tools", "vosk"),
             os.path.join(media.APP_DIR, "tools"),
             os.path.join(portable.data_dir(), "models")]
    # Source installs: `pip install vosk` puts libvosk in site-packages.
    try:
        import importlib.util
        spec = importlib.util.find_spec("vosk")
        if spec and spec.submodule_search_locations:
            roots += list(spec.submodule_search_locations)
    except Exception:
        pass
    roots += [os.path.join(p, "vosk") for p in sys.path if p]
    for root in roots:
        for name in names:
            p = os.path.join(root, name)
            if os.path.isfile(p):
                return p
    return None


def find_model():
    for d in sorted(glob.glob(os.path.join(portable.data_dir(), "models", "vosk*"))) + \
            sorted(glob.glob(os.path.join(media.APP_DIR, "models", "vosk*"))):
        if os.path.isdir(d) and os.path.isdir(os.path.join(d, "am")):
            return d
    return None


def status():
    return {"lib": find_libvosk(), "model": find_model()}


class _Lib(object):
    def __init__(self, path):
        if sys.platform.startswith("win"):
            dlldir = os.path.dirname(os.path.abspath(path))
            os.environ["PATH"] = dlldir + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(dlldir)
                except Exception:
                    pass
        lib = ctypes.CDLL(path)
        lib.vosk_model_new.restype = ctypes.c_void_p
        lib.vosk_model_new.argtypes = [ctypes.c_char_p]
        lib.vosk_recognizer_new.restype = ctypes.c_void_p
        lib.vosk_recognizer_new.argtypes = [ctypes.c_void_p, ctypes.c_float]
        lib.vosk_recognizer_set_words.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.vosk_recognizer_accept_waveform.restype = ctypes.c_int
        lib.vosk_recognizer_accept_waveform.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        for fn in ("vosk_recognizer_result", "vosk_recognizer_final_result",
                   "vosk_recognizer_partial_result"):
            f = getattr(lib, fn)
            f.restype = ctypes.c_char_p
            f.argtypes = [ctypes.c_void_p]
        lib.vosk_recognizer_free.argtypes = [ctypes.c_void_p]
        lib.vosk_model_free.argtypes = [ctypes.c_void_p]
        try:
            lib.vosk_set_log_level.argtypes = [ctypes.c_int]
            lib.vosk_set_log_level(-1)
        except Exception:
            pass
        self.lib = lib


def _cues_from_result(res):
    words = res.get("result") or []
    text = (res.get("text") or "").strip()
    if not text:
        return []
    if words:
        return [core.Cue(words[0]["start"], words[-1]["end"], text)]
    return []


def transcribe(video, progress=None):
    """(cues, error_code). Word timestamps -> organized cues."""
    lib_path, model_dir = find_libvosk(), find_model()
    if not lib_path:
        return None, "vosk-lib-missing"
    if not model_dir:
        return None, "vosk-model-missing"
    if not media.ffmpeg():
        return None, "ffmpeg-needed"
    import tempfile
    tmp = tempfile.mkdtemp(prefix="fsn-", dir=os.path.join(portable.data_dir(), "tmp"))
    try:
        return _transcribe_in_tmp(video, progress, lib_path, model_dir, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # extracted audio is private


def _transcribe_in_tmp(video, progress, lib_path, model_dir, tmp):
    import wave
    wav = os.path.join(tmp, "audio.wav")
    if not media.extract_wav16k(video, wav):
        return None, "ffmpeg-failed"
    try:
        lib = _Lib(lib_path).lib
    except Exception:
        return None, "vosk-lib-missing"
    model = lib.vosk_model_new(model_dir.encode("utf-8"))
    if not model:
        return None, "vosk-model-missing"
    rec = None
    cues = []
    try:
        wf = wave.open(wav, "rb")
        rate = wf.getframerate()
        total = max(1, wf.getnframes())
        rec = lib.vosk_recognizer_new(model, float(rate))
        lib.vosk_recognizer_set_words(rec, 1)
        done = 0
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            done += 4000
            if lib.vosk_recognizer_accept_waveform(rec, data, len(data)):
                cues += _cues_from_result(
                    json.loads(lib.vosk_recognizer_result(rec).decode("utf-8")))
            if progress:
                progress(min(1.0, done / float(total)))
        cues += _cues_from_result(
            json.loads(lib.vosk_recognizer_final_result(rec).decode("utf-8")))
        wf.close()
    finally:
        if rec:
            lib.vosk_recognizer_free(rec)
        lib.vosk_model_free(model)
    if not cues:
        return None, "no-speech"
    return core.organize_cues(cues), "ok"
