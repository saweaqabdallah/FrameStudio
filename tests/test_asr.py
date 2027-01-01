# -*- coding: utf-8 -*-
"""ASR parse/dedupe/error tests (mock Gemini replies, B0-style)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import core, transcribe as tr


class GeminiParse(unittest.TestCase):
    def test_object(self):
        cues, err = tr.parse_gemini_text(
            '{"language":"ar-EG","cues":[{"start":0.5,"end":2.5,"text":"أهلا بيك"}]}', 10, 120)
        self.assertIsNone(err); self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].start, 10.5)

    def test_fenced_array_mmss(self):
        cues, err = tr.parse_gemini_text(
            '```json\n[{"start":"00:01.500","end":"00:03.000","text":"ازيك"}]\n```', 0, 120)
        self.assertIsNone(err); self.assertEqual(cues[0].start, 1.5)

    def test_alt_keys_and_trailing_comma(self):
        cues, err = tr.parse_gemini_text(
            '{"segments":[{"startTime":1,"endTime":3,"transcript":"hello",}]}', 0, 120)
        self.assertIsNone(err); self.assertEqual(cues[0].text, "hello")

    def test_unparseable_is_named_error_not_silent(self):
        cues, err = tr.parse_gemini_text("sorry, I cannot", 0, 120)
        self.assertIsNone(cues); self.assertEqual(err, "parse_error")

    def test_no_speech_is_valid_empty(self):
        cues, err = tr.parse_gemini_text('{"language":"","cues":[]}', 0, 120)
        self.assertEqual(cues, []); self.assertIsNone(err)

    def test_clamp_to_chunk(self):
        cues, _ = tr.parse_gemini_text(
            '{"cues":[{"start":119,"end":999,"text":"x"}]}', 0, 120)
        self.assertEqual(cues[0].end, 120)

    def test_dedupe_overlap_boundary(self):
        cues = [core.Cue(118.0, 120.0, "أهلا بيك في الاستوديو"),
                core.Cue(118.4, 120.4, "أهلا بيك في الاستوديو!"),
                core.Cue(121.0, 123.0, "نكمل الشرح")]
        self.assertEqual(len(tr.dedupe_cues(cues)), 2)

    def test_arabic_errors(self):
        for code in ("no-key", "quota", "key-rejected", "parse_error",
                     "no-speech", "network", "tls"):
            self.assertTrue(any('\u0600' <= ch <= '\u06FF'
                                for ch in tr.gemini_error_ar(code)))


if __name__ == "__main__":
    unittest.main()


class CleanupAndDuration(unittest.TestCase):
    def test_duration_unknown_never_silent_truncate(self):
        from unittest import mock
        with mock.patch.object(tr, "saved_gemini_key", return_value="x"), \
             mock.patch.object(tr.media, "ffmpeg", return_value="ffmpeg"), \
             mock.patch.object(tr.media, "probe_duration", return_value=0.0):
            cues, err = tr.transcribe_gemini("v.mp4", 0)
        self.assertIsNone(cues); self.assertEqual(err, "duration-unknown")
        self.assertTrue(any('\u0600' <= ch <= '\u06FF'
                            for ch in tr.gemini_error_ar(err)))

    def test_whisper_temp_audio_deleted_on_failure(self):
        import glob, tempfile
        from unittest import mock
        from native_studio import portable
        with tempfile.TemporaryDirectory() as td:
            portable._STATE.clear()
            os.environ["FRAME_STUDIO_ROOT"] = td
            open(os.path.join(td, "portable.txt"), "w").close()
            try:
                with mock.patch.object(tr, "find_whisper", return_value="w"), \
                     mock.patch.object(tr, "find_whisper_model", return_value="m"), \
                     mock.patch.object(tr.media, "extract_wav16k",
                                       side_effect=lambda v, w: open(w, "wb").write(b"x") or True), \
                     mock.patch.object(tr.subprocess, "run",
                                       side_effect=RuntimeError("boom")):
                    cues, err = tr.transcribe_whisper("v.mp4")
                left = glob.glob(os.path.join(td, "Data", "tmp", "*"))
            finally:
                os.environ.pop("FRAME_STUDIO_ROOT", None)
                portable._STATE.clear()
        self.assertIsNone(cues); self.assertEqual(left, [])


class AtomicModelDownload(unittest.TestCase):
    def _fake_urlopen(self, payload, declared=None):
        import io
        class Resp(io.BytesIO):
            headers = {"Content-Length": str(
                len(payload) if declared is None else declared)}
            def __enter__(self): return self
            def __exit__(self, *a): self.close()
        return lambda req, timeout=60: Resp(payload)

    def test_sha_mismatch_deleted_never_installed(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "ggml-tiny.bin")
            with mock.patch.object(tr.urllib.request, "urlopen",
                                   self._fake_urlopen(b"x" * 100)):
                ok, msg = tr.download_model("https://x/m", dest, sha256="0" * 64)
            self.assertFalse(ok); self.assertEqual(msg, "sha-mismatch")
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_good_download_atomic_rename(self):
        import hashlib, tempfile
        from unittest import mock
        payload = b"model" * 100
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "sub", "ggml-tiny.bin")
            with mock.patch.object(tr.urllib.request, "urlopen",
                                   self._fake_urlopen(payload)):
                ok, msg = tr.download_model(
                    "https://x/m", dest,
                    sha256=hashlib.sha256(payload).hexdigest())
            self.assertTrue(ok)
            self.assertEqual(open(dest, "rb").read(), payload)
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_short_download_deleted(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "ggml-tiny.bin")
            with mock.patch.object(tr.urllib.request, "urlopen",
                                   self._fake_urlopen(b"x" * 10, declared=999)):
                ok, msg = tr.download_model("https://x/m", dest)
            self.assertFalse(ok); self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_finder_ignores_partial_stub(self):
        import tempfile
        from native_studio import portable
        with tempfile.TemporaryDirectory() as td:
            portable._STATE.clear()
            os.environ["FRAME_STUDIO_ROOT"] = td
            open(os.path.join(td, "portable.txt"), "w").close()
            try:
                models = os.path.join(portable.data_dir(), "models")
                os.makedirs(models, exist_ok=True)
                open(os.path.join(models, "ggml-tiny-q5_1.bin"), "wb").write(b"stub")
                open(os.path.join(models, "ggml-base-q5_1.bin.part"), "wb").write(b"x")
                self.assertIsNone(tr.find_whisper_model())
            finally:
                os.environ.pop("FRAME_STUDIO_ROOT", None)
                portable._STATE.clear()


class KeyStorageAndTkAutosave(unittest.TestCase):
    def test_dpapi_none_off_windows_and_key_roundtrip(self):
        import tempfile
        from native_studio import portable
        if sys.platform.startswith("win"):
            self.skipTest("DPAPI path exercised on Windows")
        self.assertIsNone(tr._dpapi(b"x"))
        with tempfile.TemporaryDirectory() as td:
            portable._STATE.clear()
            os.environ["FRAME_STUDIO_ROOT"] = td
            open(os.path.join(td, "portable.txt"), "w").close()
            try:
                self.assertTrue(tr.save_gemini_key("test-key-123"))
                self.assertEqual(tr.saved_gemini_key(), "test-key-123")
                self.assertTrue(tr.key_config_path().startswith(
                    os.path.join(td, "Data")))
            finally:
                os.environ.pop("FRAME_STUDIO_ROOT", None)
                portable._STATE.clear()

    def test_tk_autosave_inside_data(self):
        import tempfile
        from native_studio import portable
        try:
            from native_studio import app as tk_app
        except Exception:
            self.skipTest("tkinter unavailable")
        with tempfile.TemporaryDirectory() as td:
            portable._STATE.clear()
            os.environ["FRAME_STUDIO_ROOT"] = td
            open(os.path.join(td, "portable.txt"), "w").close()
            try:
                self.assertTrue(tk_app.autosave_path().startswith(
                    os.path.join(td, "Data")))
            finally:
                os.environ.pop("FRAME_STUDIO_ROOT", None)
                portable._STATE.clear()
