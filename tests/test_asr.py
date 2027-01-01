# -*- coding: utf-8 -*-
"""ASR parse/dedupe/error tests (mock Gemini replies, B0-style)."""
import contextlib, io, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import core, groq, transcribe as tr


@contextlib.contextmanager
def no_proxy():
    """Hermetic: ignore any HTTPS_PROXY in the test environment so
    mocked urlopen is really the transport under test."""
    from unittest import mock
    with mock.patch.object(tr.urllib.request, "getproxies",
                           return_value={}):
        yield


def http_error(status, body, headers=None):
    import urllib.error
    return urllib.error.HTTPError(
        "https://example.invalid/x", status, "err", headers or {},
        io.BytesIO(body.encode("utf-8")))


class FakeResp(io.BytesIO):
    headers = {}
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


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
    def setUp(self):
        from unittest import mock
        p = mock.patch.object(tr.urllib.request, "getproxies",
                              return_value={})
        p.start(); self.addCleanup(p.stop)

    def _fake_urlopen(self, payload, declared=None):
        import io
        class Resp(io.BytesIO):
            headers = {"Content-Length": str(
                len(payload) if declared is None else declared)}
            def __enter__(self): return self
            def __exit__(self, *a): self.close()
        return lambda req, timeout=60, context=None: Resp(payload)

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

    def test_short_download_keeps_part_for_resume(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "ggml-tiny.bin")
            with mock.patch.object(tr.urllib.request, "urlopen",
                                   self._fake_urlopen(b"x" * 10, declared=999)):
                ok, msg = tr.download_model("https://x/m", dest)
            self.assertFalse(ok); self.assertFalse(os.path.exists(dest))
            # .part KEPT so next call resumes via Range (Tour A).
            self.assertTrue(os.path.exists(dest + ".part"))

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


def _portable_root(td):
    from native_studio import portable
    portable._STATE.clear()
    os.environ["FRAME_STUDIO_ROOT"] = td
    open(os.path.join(td, "portable.txt"), "w").close()
    return portable


def _portable_clear(portable):
    os.environ.pop("FRAME_STUDIO_ROOT", None)
    portable._STATE.clear()


def _gemini_ok_body(text='{"cues":[]}'):
    import json
    return json.dumps({"candidates": [{"content": {"parts": [
        {"text": text}]}}]}).encode("utf-8")


class HttpErrorDiscrimination(unittest.TestCase):
    def test_body_distinguishes_key_quota_model_safety(self):
        cases = [
            (400, '{"error":{"status":"INVALID_ARGUMENT","details":'
                  '[{"reason":"API_KEY_INVALID"}]}}', "key-rejected"),
            (400, '{"error":{"message":"API key not valid. Please pass '
                  'a valid API key."}}', "key-rejected"),
            (429, '{"error":{"status":"RESOURCE_EXHAUSTED"}}', "quota"),
            (404, '{"error":{"message":"models/x is not found for API '
                  'version v1beta"}}', "model"),
            (400, '{"error":{"message":"Request blocked for SAFETY"}}',
             "blocked"),
            (403, '{"error":{"status":"PERMISSION_DENIED"}}', "permission"),
            (400, '{"error":{"message":"audio too short"}}', "bad-request"),
            (401, '', "key-rejected"),
            (503, '', "server"),
            (408, '', "timeout"),
        ]
        for status, body, want in cases:
            code, _r = tr.classify_http_error(status, body)
            self.assertEqual(code, want, (status, body))

    def test_retryable_flags(self):
        self.assertTrue(tr.classify_http_error(429, "")[1])
        self.assertTrue(tr.classify_http_error(500, "")[1])
        self.assertFalse(tr.classify_http_error(
            400, "API_KEY_INVALID")[1])

    def test_network_timeout_proxy_tls_distinct(self):
        import socket, ssl, urllib.error
        self.assertEqual(tr.classify_network_error(
            socket.timeout("timed out"))[0], "timeout")
        self.assertEqual(tr.classify_network_error(
            urllib.error.URLError("Tunnel connection failed: 407"))[0],
            "proxy")
        self.assertEqual(tr.classify_network_error(
            ssl.SSLError("bad cert"))[0], "tls")
        for code in ("timeout", "proxy", "server", "blocked",
                     "permission", "bad-request", "too-big"):
            self.assertTrue(any('\u0600' <= ch <= '\u06FF'
                                for ch in tr.gemini_error_ar(code)), code)

    def test_safety_block_in_200_response(self):
        import json
        from unittest import mock
        body = json.dumps({"promptFeedback": {
            "blockReason": "SAFETY"}}).encode("utf-8")
        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen",
                lambda req, timeout=180, context=None: FakeResp(body)):
            ok, code = tr.test_gemini_key("k", sleep=lambda s: None)
        self.assertFalse(ok); self.assertEqual(code, "blocked")


class RetryBackoff(unittest.TestCase):
    def test_429_then_success_respects_retry_after(self):
        from unittest import mock
        calls, sleeps = [], []

        def fake(req, timeout=180, context=None):
            calls.append(1)
            if len(calls) == 1:
                raise http_error(429, "RESOURCE_EXHAUSTED",
                                 {"Retry-After": "7"})
            return FakeResp(_gemini_ok_body())

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", fake):
            ok, code = tr.test_gemini_key("k", sleep=sleeps.append,
                                          rng=lambda: 0.5)
        self.assertTrue(ok); self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [7.0])

    def test_5xx_exponential_backoff_then_server(self):
        from unittest import mock
        calls, sleeps = [], []

        def fake(req, timeout=180, context=None):
            calls.append(1)
            raise http_error(503, "unavailable")

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", fake):
            ok, code = tr.test_gemini_key("k", sleep=sleeps.append,
                                          rng=lambda: 1.0)
        self.assertFalse(ok); self.assertEqual(code, "server")
        self.assertEqual(len(calls), 3)          # 1 + 2 retries
        self.assertEqual(sleeps, [1.0, 2.0])     # exponential, jitter=1

    def test_bad_key_never_retried(self):
        from unittest import mock
        calls = []

        def fake(req, timeout=180, context=None):
            calls.append(1)
            raise http_error(400, '{"reason":"API_KEY_INVALID"}')

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", fake):
            ok, code = tr.test_gemini_key("k", sleep=lambda s: None)
        self.assertEqual((ok, code), (False, "key-rejected"))
        self.assertEqual(len(calls), 1)

    def test_timeout_code_after_retries(self):
        import socket
        from unittest import mock
        calls = []

        def fake(req, timeout=180, context=None):
            calls.append(1)
            raise socket.timeout("timed out")

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", fake):
            ok, code = tr.test_gemini_key("k", sleep=lambda s: None,
                                          rng=lambda: 0.0)
        self.assertEqual((ok, code), (False, "timeout"))
        self.assertEqual(len(calls), 3)

    def test_proxy_env_used_explicitly(self):
        from unittest import mock
        seen = {}

        class Opener(object):
            def open(self, req, timeout=180):
                seen["timeout"] = timeout
                return FakeResp(_gemini_ok_body())

        def fake_build_opener(*handlers):
            seen["handlers"] = handlers
            return Opener()

        with mock.patch.object(
                tr.urllib.request, "getproxies",
                return_value={"https": "http://proxy.invalid:3128"}), \
             mock.patch.object(tr.urllib.request, "build_opener",
                               fake_build_opener):
            ok, code = tr.test_gemini_key("k", sleep=lambda s: None)
        self.assertTrue(ok)
        proxy_handlers = [h for h in seen["handlers"]
                          if isinstance(h, tr.urllib.request.ProxyHandler)]
        self.assertEqual(len(proxy_handlers), 1)
        self.assertEqual(proxy_handlers[0].proxies,
                         {"https": "http://proxy.invalid:3128"})

    def test_chunk_quota_falls_to_next_model_key_stops(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            def extract(v, w, s=None, l=None):
                open(w, "wb").write(b"wav"); return True
            seq = [tr.TranscribeError("quota", True),
                   '{"cues":[{"start":0,"end":1,"text":"hi"}]}']
            with mock.patch.object(tr.media, "extract_wav16k", extract), \
                 mock.patch.object(tr, "_gemini_call",
                                   side_effect=seq) as call:
                cues, msg = tr._transcribe_gemini_chunks(
                    "v.mp4", 60, "auto", None, "k", td, 120.0, 118.0)
            self.assertEqual(msg, "ok"); self.assertEqual(call.call_count, 2)
            with mock.patch.object(tr.media, "extract_wav16k", extract), \
                 mock.patch.object(
                     tr, "_gemini_call",
                     side_effect=tr.TranscribeError("key-rejected")) as call:
                cues, msg = tr._transcribe_gemini_chunks(
                    "v.mp4", 60, "auto", None, "k", td, 120.0, 118.0)
            self.assertEqual((cues, msg), (None, "key-rejected"))
            self.assertEqual(call.call_count, 1)


class AtomicKeySave(unittest.TestCase):
    def test_preserves_other_keys_and_no_temp_left(self):
        import glob, json, tempfile
        if sys.platform.startswith("win"):
            self.skipTest("plaintext path is off-Windows")
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                self.assertTrue(tr.save_gemini_key("gem-key"))
                self.assertTrue(groq.save_groq_key("groq-key"))
                self.assertEqual(tr.saved_gemini_key(), "gem-key")
                self.assertEqual(groq.saved_groq_key(), "groq-key")
                data = json.load(open(tr.key_config_path()))
                self.assertEqual(data["gemini_api_key"], "gem-key")
                self.assertEqual(data["groq_api_key"], "groq-key")
                left = glob.glob(os.path.join(td, "Data", ".config-*"))
                self.assertEqual(left, [])
            finally:
                _portable_clear(portable)

    def test_failed_replace_keeps_old_config(self):
        import glob, tempfile
        from unittest import mock
        if sys.platform.startswith("win"):
            self.skipTest("plaintext path is off-Windows")
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                self.assertTrue(tr.save_gemini_key("old-key"))
                with mock.patch.object(tr.os, "replace",
                                       side_effect=OSError("boom")):
                    self.assertFalse(tr.save_gemini_key("new-key"))
                self.assertEqual(tr.saved_gemini_key(), "old-key")
                self.assertEqual(
                    glob.glob(os.path.join(td, "Data", ".config-*")), [])
            finally:
                _portable_clear(portable)

    def test_corrupt_config_kept_as_bak(self):
        import tempfile
        if sys.platform.startswith("win"):
            self.skipTest("plaintext path is off-Windows")
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                path = tr.key_config_path()
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").write("{not json")
                self.assertTrue(tr.save_gemini_key("k2"))
                self.assertTrue(os.path.isfile(path + ".bak"))
                self.assertEqual(tr.saved_gemini_key(), "k2")
            finally:
                _portable_clear(portable)

    def test_consent_copy_arabic(self):
        for text, who in ((tr.GEMINI_CONSENT_AR, "Gemini"),
                          (groq.GROQ_CONSENT_AR, "Groq")):
            self.assertIn(who, text)
            self.assertTrue(any('\u0600' <= ch <= '\u06FF'
                                for ch in text))
            self.assertIn("أوفلاين", text)


class ModelZipHardening(unittest.TestCase):
    def _zip(self, td, entries):
        import zipfile
        path = os.path.join(td, "pack.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in entries:
                z.writestr(name, data)
        return path

    def _install(self, td, zip_path):
        portable = _portable_root(td)
        try:
            return tr.install_model_zip(zip_path), os.path.join(
                portable.data_dir(), "models")
        finally:
            _portable_clear(portable)

    def test_sha256sums_ok_and_mismatch_rejected_clean(self):
        import hashlib, tempfile
        payload = b"model-bytes" * 10
        good = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            z = self._zip(td, [("vosk/am/final.mdl", payload),
                               ("SHA256SUMS.txt",
                                "%s  vosk/am/final.mdl\n" % good)])
            (ok, msg), models = self._install(td, z)
            self.assertTrue(ok, msg)
            self.assertTrue(os.path.isfile(
                os.path.join(models, "vosk", "am", "final.mdl")))
        with tempfile.TemporaryDirectory() as td:
            z = self._zip(td, [("vosk/am/final.mdl", payload),
                               ("SHA256SUMS.txt",
                                "%s  vosk/am/final.mdl\n" % ("0" * 64))])
            (ok, msg), models = self._install(td, z)
            self.assertEqual((ok, msg), (False, "sha-mismatch"))
            self.assertFalse(os.path.exists(os.path.join(models, "vosk")))

    def test_sha256sums_missing_listed_file_rejected(self):
        import hashlib, tempfile
        with tempfile.TemporaryDirectory() as td:
            z = self._zip(td, [("a.bin", b"x"),
                               ("SHA256SUMS.txt", "%s  ghost.bin\n"
                                % hashlib.sha256(b"x").hexdigest())])
            (ok, msg), _m = self._install(td, z)
            self.assertEqual((ok, msg), (False, "sha-mismatch"))

    def test_zip_slip_variants_rejected(self):
        import tempfile
        for evil in ("../evil.txt", "..\\evil.txt",
                     "models_evil/../../evil.txt", "/abs.txt",
                     "C:/evil.txt"):
            with tempfile.TemporaryDirectory() as td:
                z = self._zip(td, [(evil, b"x"), ("ok.bin", b"y")])
                (ok, msg), models = self._install(td, z)
                self.assertFalse(ok, evil)
                self.assertFalse(os.path.exists(
                    os.path.join(td, "evil.txt")), evil)

    def test_symlink_entry_rejected(self):
        import tempfile, zipfile
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "pack.zip")
            info = zipfile.ZipInfo("link.bin")
            info.external_attr = 0o120777 << 16
            with zipfile.ZipFile(path, "w") as z:
                z.writestr(info, "/etc/passwd")
            (ok, msg), _m = self._install(td, path)
            self.assertFalse(ok)

    def test_size_and_entry_caps(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            z = self._zip(td, [("a.bin", b"x" * 100), ("b.bin", b"y")])
            with mock.patch.object(tr, "MAX_ZIP_TOTAL_BYTES", 50):
                (ok, msg), _m = self._install(td, z)
            self.assertEqual((ok, msg), (False, "zip-too-big"))
            with mock.patch.object(tr, "MAX_ZIP_ENTRIES", 1):
                (ok, msg), _m = self._install(td, z)
            self.assertEqual((ok, msg), (False, "zip-too-big"))
            with mock.patch.object(tr, "MAX_ZIP_RATIO_MIN_BYTES", 10), \
                 mock.patch.object(tr, "MAX_ZIP_RATIO", 1):
                big = self._zip(td, [("a.bin", b"\0" * 100000)])
                (ok, msg), _m = self._install(td, big)
            self.assertEqual((ok, msg), (False, "zip-too-big"))

    def test_download_size_cap(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "m.bin")

            class Resp(FakeResp):
                headers = {"Content-Length": "9999"}
            with no_proxy(), mock.patch.object(
                    tr.urllib.request, "urlopen",
                    lambda req, timeout=60, context=None: Resp(b"x" * 10)):
                ok, msg = tr.download_model("https://x/m", dest,
                                            max_bytes=100)
            self.assertEqual((ok, msg), (False, "too-big"))
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))


class GroqAdapter(unittest.TestCase):
    def test_multipart_request_shape_and_segments(self):
        import json
        from unittest import mock
        seen = {}
        body = json.dumps({"text": "أهلا بيك", "segments": [
            {"start": 0.5, "end": 2.0, "text": " أهلا بيك "},
            {"start": 2.0, "end": 999, "text": "نكمل"}]}).encode("utf-8")

        def fake(req, timeout=300, context=None):
            seen["url"] = req.full_url
            seen["auth"] = req.get_header("Authorization")
            seen["ctype"] = req.get_header("Content-type")
            seen["data"] = req.data
            return FakeResp(body)

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", fake):
            data = groq._groq_call(b"RIFFwav", "secret-key", "ar",
                                   sleep=lambda s: None)
        self.assertEqual(seen["url"], groq.GROQ_URL)
        self.assertEqual(seen["auth"], "Bearer secret-key")
        self.assertIn("multipart/form-data; boundary=", seen["ctype"])
        for needle in (b"whisper-large-v3-turbo", b"verbose_json",
                       b"timestamp_granularities[]", b"audio.wav",
                       b"RIFFwav", b'name="language"'):
            self.assertIn(needle, seen["data"])
        cues, err = groq.parse_groq_response(data, 10, 600)
        self.assertIsNone(err)
        self.assertEqual(cues[0].start, 10.5)
        self.assertEqual(cues[1].end, 610)   # clamped to chunk

    def test_groq_errors_and_retry(self):
        from unittest import mock
        calls = []

        def bad_key(req, timeout=300, context=None):
            calls.append(1)
            raise http_error(401, '{"error":{"code":"invalid_api_key"}}')

        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen", bad_key):
            with self.assertRaises(tr.TranscribeError) as cm:
                groq._groq_call(b"x", "k", sleep=lambda s: None)
        self.assertEqual(cm.exception.code, "key-rejected")
        self.assertEqual(len(calls), 1)

        import json
        seq = [http_error(429, '{"error":{"code":"rate_limit_exceeded"}}'),
               FakeResp(json.dumps({"text": "", "segments": []})
                        .encode("utf-8"))]
        sleeps = []
        with no_proxy(), mock.patch.object(
                tr.urllib.request, "urlopen",
                lambda req, timeout=300, context=None: (_ for _ in ()).throw(seq.pop(0)) if isinstance(seq[0], Exception) else seq.pop(0)):
            data = groq._groq_call(b"x", "k", sleep=sleeps.append,
                                   rng=lambda: 0.0)
        self.assertEqual(data["segments"], [])
        self.assertEqual(len(sleeps), 1)

    def test_parse_fallback_and_no_speech(self):
        cues, err = groq.parse_groq_response({"text": "hello"}, 5, 60)
        self.assertEqual((cues[0].start, cues[0].end), (5, 65))
        cues, err = groq.parse_groq_response(
            {"text": "", "segments": []}, 0, 60)
        self.assertEqual(cues, []); self.assertIsNone(err)
        cues, err = groq.parse_groq_response("nope", 0, 60)
        self.assertEqual(err, "parse_error")

    def test_transcribe_groq_end_to_end_mocked(self):
        import json, tempfile
        from unittest import mock
        body = json.dumps({"text": "hi", "segments": [
            {"start": 1, "end": 2, "text": "hi"}]}).encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                self.assertTrue(groq.save_groq_key("gk"))
                with no_proxy(), \
                     mock.patch.object(groq.media, "ffmpeg",
                                       return_value="ffmpeg"), \
                     mock.patch.object(
                         groq.media, "extract_wav16k",
                         side_effect=lambda v, w, s=None, l=None:
                             open(w, "wb").write(b"wav") or True), \
                     mock.patch.object(
                         tr.urllib.request, "urlopen",
                         lambda req, timeout=300, context=None:
                             FakeResp(body)):
                    cues, msg = groq.transcribe_groq(
                        "v.mp4", 60, "en", sleep=lambda s: None)
                self.assertEqual(msg, "ok")
                self.assertEqual(cues[0].text, "hi")
            finally:
                _portable_clear(portable)

    def test_groq_arabic_errors(self):
        for code in ("no-key", "quota", "key-rejected", "timeout",
                     "proxy", "server", "too-big", "network", "model"):
            self.assertTrue(any('\u0600' <= ch <= '\u06FF'
                                for ch in groq.groq_error_ar(code)), code)


def _write_wav(path, seconds=1.0, amplitude=0):
    import array, math, wave
    frames = array.array("h", [
        int(amplitude * math.sin(2 * math.pi * 440 * i / 16000))
        for i in range(int(16000 * seconds))])
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(frames.tobytes())


class TourSpeed(unittest.TestCase):
    def test_whisper_threads_and_quant_preference(self):
        self.assertEqual(tr.whisper_threads(1), 1)
        self.assertEqual(tr.whisper_threads(2), 2)
        self.assertEqual(tr.whisper_threads(64), 4)
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                models = os.path.join(portable.data_dir(), "models")
                os.makedirs(models, exist_ok=True)
                for name, mb in (("ggml-base.bin", 60),
                                 ("ggml-base-q5_1.bin", 57),
                                 ("ggml-tiny-q5_1.bin", 31)):
                    with open(os.path.join(models, name), "wb") as f:
                        f.truncate(mb * 1024 * 1024)
                # lite: smallest quantized; best: largest quantized;
                # unquantized never wins over quantized.
                self.assertTrue(tr.find_whisper_model().endswith(
                    "ggml-tiny-q5_1.bin"))
                self.assertTrue(tr.find_whisper_model("best").endswith(
                    "ggml-base-q5_1.bin"))
            finally:
                _portable_clear(portable)
        self.assertIn("lite", tr.GEMINI_MODELS[0])  # faster model first

    def test_silence_gate(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            silent = os.path.join(td, "s.wav"); _write_wav(silent, 1, 0)
            loud = os.path.join(td, "l.wav"); _write_wav(loud, 1, 8000)
            quiet = os.path.join(td, "q.wav"); _write_wav(quiet, 1, 300)
            junk = os.path.join(td, "j.wav")
            open(junk, "wb").write(b"not a wav")
            self.assertTrue(tr.is_silent_wav(silent))
            self.assertFalse(tr.is_silent_wav(loud))
            self.assertFalse(tr.is_silent_wav(quiet))  # quiet speech passes
            self.assertFalse(tr.is_silent_wav(junk))   # unknown: never skip

    def test_parallel_chunks_ordered_and_faster(self):
        import tempfile, time
        from unittest import mock

        def extract(v, w, s=None, l=None):
            _write_wav(w, 0.1, 8000); return True

        def slow_call(model, prompt, key, audio, sleep=None, rng=None):
            # Later chunks finish first: merge must still be ordered.
            time.sleep(0.05)
            return '{"cues":[{"start":0,"end":1,"text":"x"}]}'

        with tempfile.TemporaryDirectory() as td:
            progress = []
            with mock.patch.object(tr.media, "extract_wav16k", extract), \
                 mock.patch.object(tr, "_gemini_call", slow_call):
                t0 = time.time()
                cues, msg = tr._transcribe_gemini_chunks(
                    "v.mp4", 700, "auto", lambda d, t: progress.append((d, t)), "k", td,
                    120.0, 118.0, workers=1)
                seq = time.time() - t0
                t0 = time.time()
                cues2, msg2 = tr._transcribe_gemini_chunks(
                    "v.mp4", 700, "auto", None, "k", td,
                    120.0, 118.0, workers=3)
                par = time.time() - t0
        self.assertEqual((msg, msg2), ("ok", "ok"))
        self.assertEqual([c.start for c in cues],
                         sorted(c.start for c in cues))
        self.assertEqual(len(cues), len(cues2))
        self.assertLess(par, seq * 0.75)  # 6 chunks, cap-3 pool
        self.assertEqual(progress[-1], (6, 6))

    def test_silent_chunk_not_uploaded(self):
        import tempfile
        from unittest import mock
        calls = []

        def extract(v, w, s=None, l=None):
            _write_wav(w, 0.1, 0 if s == 0 else 8000); return True

        def call(model, prompt, key, audio, sleep=None, rng=None):
            calls.append(1)
            return '{"cues":[{"start":0,"end":1,"text":"hi"}]}'

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(tr.media, "extract_wav16k", extract), \
                 mock.patch.object(tr, "_gemini_call", call):
                cues, msg = tr._transcribe_gemini_chunks(
                    "v.mp4", 200, "auto", None, "k", td, 120.0, 118.0)
        self.assertEqual(msg, "ok")
        self.assertEqual(len(calls), 1)  # first chunk silent: skipped

    def test_result_cache_roundtrip_and_clear(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                video = os.path.join(td, "v.mp4")
                open(video, "wb").write(b"video-bytes")
                cues = [core.Cue(0, 1, "أهلا"), core.Cue(1, 2, "بيك")]
                self.assertIsNone(tr.cache_get(video, "gemini", "ar"))
                self.assertTrue(tr.cache_put(video, "gemini", "ar", cues))
                got = tr.cache_get(video, "gemini", "ar")
                self.assertEqual([c.text for c in got], ["أهلا", "بيك"])
                # Different engine/language = different entry.
                self.assertIsNone(tr.cache_get(video, "groq", "ar"))
                self.assertEqual(tr.clear_cache(), 1)
                self.assertIsNone(tr.cache_get(video, "gemini", "ar"))
            finally:
                _portable_clear(portable)


class TourAmanda(unittest.TestCase):
    def test_engine_order_and_quality_labels(self):
        self.assertEqual(tr.ENGINE_ORDER,
                         ["gemini", "whisper", "tinyasr", "vosk"])
        self.assertEqual(tr.ENGINE_QUALITY_AR["gemini"], "أفضل")
        self.assertEqual(tr.ENGINE_QUALITY_AR["whisper"], "متوازن")
        self.assertEqual(tr.ENGINE_QUALITY_AR["tinyasr"], "مسودة سريعة")
        self.assertIn("أفضل", tr.engine_label_ar("gemini"))
        self.assertFalse(tr.TINYASR_ENABLED)
        for key in ("egyptian_wer_max", "timestamp_drift_max_s",
                    "silence_hallucination", "ram_max_mb", "win7_must_run"):
            self.assertIn(key, tr.TINYASR_KILL_CRITERIA)

    def test_consent_per_project(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                video = os.path.join(td, "v.mp4")
                open(video, "wb").write(b"x")
                self.assertFalse(tr.has_consent(video, "gemini"))
                self.assertTrue(tr.remember_consent(video, "gemini"))
                self.assertTrue(tr.has_consent(video, "gemini"))
                self.assertFalse(tr.has_consent(video, "groq"))
                # File changed -> consent asked again.
                open(video, "wb").write(b"different-size")
                self.assertFalse(tr.has_consent(video, "gemini"))
                tr.remember_consent(video, "gemini")
                tr.forget_consent(video)
                self.assertFalse(tr.has_consent(video, "gemini"))
            finally:
                _portable_clear(portable)

    def test_validate_cues_repairs(self):
        cues = [core.Cue(5, 4, "b"), core.Cue(-1, 2, "a"),
                core.Cue(8, 99, "c"), core.Cue(3, 3, "  ")]
        fixed, issues = tr.validate_cues(cues, duration=10)
        self.assertEqual([c.text for c in fixed], ["a", "b", "c"])
        self.assertEqual(fixed[0].start, 0)
        self.assertGreater(fixed[1].end, fixed[1].start)
        self.assertLessEqual(fixed[2].end, 10)
        starts = [c.start for c in fixed]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(issues)

    def test_pack_manifest_green_red_uninstall(self):
        import hashlib, tempfile
        with tempfile.TemporaryDirectory() as td:
            portable = _portable_root(td)
            try:
                models = os.path.join(portable.data_dir(), "models")
                os.makedirs(os.path.join(models, "vosk"))
                payload = b"model" * 100
                open(os.path.join(models, "vosk", "a.mdl"), "wb").write(payload)
                manifest = {"name": "vosk-ar", "files": [{
                    "path": "vosk/a.mdl", "size": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest()}]}
                self.assertEqual(tr.check_pack(manifest)["status"], "green")
                open(os.path.join(models, "vosk", "a.mdl"), "wb").write(b"bad")
                red = tr.check_pack(manifest)
                self.assertEqual(red["status"], "red")
                # Hostile manifest cannot delete outside the root.
                evil = {"name": "x", "files": [{"path": "../consent.json"}]}
                self.assertEqual(tr.uninstall_pack(evil), 0)
                self.assertEqual(tr.uninstall_pack(manifest), 1)
                self.assertEqual(tr.check_pack(manifest)["files"][0]
                                 ["reason"], "missing")
            finally:
                _portable_clear(portable)

    def test_download_resume_range(self):
        import hashlib, tempfile
        from unittest import mock
        payload = b"0123456789" * 100
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "m.bin")
            open(dest + ".part", "wb").write(payload[:400])
            seen = {}

            class Resp(FakeResp):
                status = 206
                headers = {"Content-Length": str(len(payload) - 400)}

            def fake(req, timeout=60, context=None):
                seen["range"] = req.get_header("Range")
                return Resp(payload[400:])

            with no_proxy(), mock.patch.object(
                    tr.urllib.request, "urlopen", fake):
                ok, msg = tr.download_model(
                    "https://x/m", dest,
                    sha256=hashlib.sha256(payload).hexdigest())
            self.assertTrue(ok, msg)
            self.assertEqual(seen["range"], "bytes=400-")
            self.assertEqual(open(dest, "rb").read(), payload)

    def test_download_resume_server_ignores_range_restarts(self):
        import hashlib, tempfile
        from unittest import mock
        payload = b"abcdef" * 100
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "m.bin")
            open(dest + ".part", "wb").write(b"STALE-PREFIX")

            class Resp(FakeResp):
                status = 200
                headers = {"Content-Length": str(len(payload))}

            with no_proxy(), mock.patch.object(
                    tr.urllib.request, "urlopen",
                    lambda req, timeout=60, context=None: Resp(payload)):
                ok, msg = tr.download_model(
                    "https://x/m", dest,
                    sha256=hashlib.sha256(payload).hexdigest())
            self.assertTrue(ok, msg)
            self.assertEqual(open(dest, "rb").read(), payload)
