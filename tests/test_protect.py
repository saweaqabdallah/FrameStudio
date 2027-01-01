# -*- coding: utf-8 -*-
"""Failure-simulation tests for errors.py (exact recognizer) and
protect.py (protection layers). Every test breaks something on purpose
and asserts the app names it exactly / recovers from it."""
import errno
import io
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import errors, protect


class TestRecognizeCodes(unittest.TestCase):
    def test_exact_codes_passthrough(self):
        for code in ("quota", "key-rejected", "ffmpeg-needed", "tls",
                     "vosk-model-missing", "disk-full", "corrupt-media",
                     "json-corrupt", "bad-zip", "memory"):
            entry = errors.recognize(code)
            self.assertEqual(entry.code, code)
            self.assertTrue(entry.cause_ar and entry.fix_ar and entry.title_ar)
            self.assertIn(entry.severity, ("info", "warning", "error", "fatal"))

    def test_aliases(self):
        self.assertEqual(errors.recognize("429").code, "quota")
        self.assertEqual(errors.recognize("ENOSPC").code, "disk-full")
        self.assertEqual(errors.recognize("oom").code, "memory")

    def test_unknown_and_none_never_raise(self):
        self.assertEqual(errors.recognize("blorp zzz").code, "unknown")
        self.assertEqual(errors.recognize(None).code, "unknown")
        self.assertEqual(errors.recognize(12345).code, "unknown")

    def test_every_catalog_entry_complete(self):
        for code in errors.catalog_codes():
            e = errors.entry_for(code)
            self.assertTrue(all([e.title_ar, e.cause_ar, e.fix_ar, e.action]),
                            code)


class TestRecognizeMessages(unittest.TestCase):
    CASES = [
        ("RESOURCE_EXHAUSTED: quota exceeded", "quota"),
        ("HTTP 429 Too Many Requests", "quota"),
        ("API_KEY_INVALID: API key not valid", "key-rejected"),
        ("Incorrect API key provided", "key-rejected"),
        ("SSL: CERTIFICATE_VERIFY_FAILED", "tls"),
        ("Tunnel connection failed: 407 Proxy Authentication", "proxy"),
        ("The read operation timed out", "timeout"),
        ("getaddrinfo failed: Name or service not known", "network"),
        ("Connection refused", "network"),
        ("503 Service Unavailable", "server"),
        ("PERMISSION_DENIED: API not enabled", "permission"),
        ("models/gemini-x is not found for API version v1", "model"),
        ("moov atom not found", "corrupt-media"),
        ("Invalid data found when processing input", "corrupt-media"),
        ("Conversion failed!", "ffmpeg-failed"),
        ("Unknown encoder 'libx264'", "ffmpeg-failed"),
        ("ffmpeg: command not found", "ffmpeg-needed"),
        ("No space left on device", "disk-full"),
        ("ffmpeg error: No space left on device", "disk-full"),  # beats ffmpeg
        ("Cannot allocate memory", "memory"),
        ("Permission denied: /x/y.mp4", "file-permission"),
        ("The process cannot access the file because it is being used by "
         "another process", "file-locked"),
        ("Read-only file system", "read-only"),
        ("File name too long", "path-too-long"),
        ("File is not a zip file", "bad-zip"),
        ("Expecting value: line 1 column 1 (char 0)", "json-corrupt"),
        ("sha256 mismatch for model.zip", "sha-mismatch"),
        ("Payload Too Large", "too-big"),
        ("UnicodeDecodeError: codec can't decode byte 0xff", "encoding"),
        ("No such file or directory: 'movie.mp4'", "file-not-found"),
        ("Unsupported codec", "unsupported-format"),
    ]

    def test_message_patterns(self):
        for text, code in self.CASES:
            self.assertEqual(errors.recognize(text).code, code, text)

    def test_retryable_flags(self):
        self.assertTrue(errors.recognize("quota").retryable)
        self.assertTrue(errors.recognize("network").retryable)
        self.assertFalse(errors.recognize("key-rejected").retryable)
        self.assertFalse(errors.recognize("disk-full").retryable)


class TestRecognizeExceptions(unittest.TestCase):
    def test_exception_types(self):
        cases = [
            (MemoryError(), "memory"),
            (PermissionError(errno.EACCES, "denied"), "file-permission"),
            (FileNotFoundError(errno.ENOENT, "gone", "movie.mp4"),
             "file-not-found"),
            (FileNotFoundError(errno.ENOENT, "gone", "ffmpeg.exe"),
             "ffmpeg-needed"),
            (IsADirectoryError(errno.EISDIR, "dir"), "path-is-folder"),
            (TimeoutError("slow"), "timeout"),
            (ConnectionResetError("reset"), "network"),
            (ssl.SSLError("cert"), "tls"),
            (zipfile.BadZipFile("bad"), "bad-zip"),
            (OSError(errno.ENOSPC, "full"), "disk-full"),
            (OSError(errno.EROFS, "ro"), "read-only"),
            (subprocess.TimeoutExpired(cmd=["ffmpeg"], timeout=5), "timeout"),
            (subprocess.CalledProcessError(1, ["ffmpeg", "-i", "x"]),
             "ffmpeg-failed"),
            (subprocess.CalledProcessError(1, ["whisper-cli"]),
             "tool-failed"),
        ]
        for exc, code in cases:
            self.assertEqual(errors.recognize(exc).code, code, repr(exc))

    def test_json_decode_error(self):
        try:
            json.loads("{broken")
        except ValueError as exc:
            self.assertEqual(errors.recognize(exc).code, "json-corrupt")

    def test_named_code_attribute(self):
        class FakeTranscribeError(Exception):
            code = "vosk-model-missing"
        self.assertEqual(errors.recognize(FakeTranscribeError()).code,
                         "vosk-model-missing")

    def test_http_and_url_errors(self):
        for status, code in [(401, "key-rejected"), (404, "model"),
                             (413, "too-big"), (429, "quota"),
                             (503, "server")]:
            exc = urllib.error.HTTPError("https://x", status, "m", {}, io.BytesIO(b""))
            self.assertEqual(errors.recognize(exc).code, code, status)
        exc = urllib.error.URLError(ssl.SSLError("cert verify failed"))
        self.assertEqual(errors.recognize(exc).code, "tls")
        exc = urllib.error.URLError("connection refused")
        self.assertEqual(errors.recognize(exc).code, "network")


class TestScrubAndReport(unittest.TestCase):
    SECRET = "AIzaSyDUMMYKEY1234567890abcdef"

    def test_scrub_secrets_and_username_paths(self):
        text = ("key=%s Bearer abc.def token: xyz123 "
                "C:\\Users\\halwa\\Videos\\a.mp4 /home/halwa/a.mp4 "
                "https://api.example/v1?key=%s&x=1 mail me@example.com"
                % (self.SECRET, self.SECRET))
        out = errors.scrub(text)
        self.assertNotIn(self.SECRET, out)
        self.assertNotIn("halwa", out)
        self.assertNotIn("me@example.com", out)
        self.assertIn("<user>", out)
        self.assertIn("a.mp4", out)  # filename survives, username does not

    def test_copy_report_scrubbed_and_complete(self):
        try:
            raise OSError(errno.ENOSPC,
                          "No space left, key=%s" % self.SECRET)
        except OSError as exc:
            report = errors.build_copy_report(
                exc, context={"step": "export", "api_key": self.SECRET},
                app_version="9.9")
        self.assertIn("disk-full", report)
        self.assertIn("القرص مليان", report)
        self.assertIn("فضّي مساحة", report)
        self.assertNotIn(self.SECRET, report)
        self.assertIn("export", report)

    def test_format_ar(self):
        text = errors.format_ar(errors.recognize("quota"))
        self.assertIn("الحل:", text)


class ProtectBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def p(self, name):
        return os.path.join(self.dir, name)


class TestAtomicWrite(ProtectBase):
    def test_write_and_backup_rotation(self):
        path = self.p("project.json")
        for i in range(5):
            protect.atomic_write_json(path, {"v": i})
        data, src = protect.safe_load_json(path)
        self.assertEqual((data, src), ({"v": 4}, None))
        # .bak1 is the previous good copy, rotation capped at 3
        self.assertEqual(protect.load_json_or_default(path + ".bak1"), {"v": 3})
        self.assertEqual(protect.load_json_or_default(path + ".bak2"), {"v": 2})
        self.assertEqual(protect.load_json_or_default(path + ".bak3"), {"v": 1})
        self.assertFalse(os.path.exists(path + ".bak4"))
        leftovers = [n for n in os.listdir(self.dir) if n.endswith(".part")]
        self.assertEqual(leftovers, [])

    def test_failed_replace_keeps_original_and_cleans_temp(self):
        path = self.p("project.json")
        protect.atomic_write_json(path, {"v": "good"})
        with mock.patch.object(protect.os, "replace",
                               side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaises(OSError):
                protect.atomic_write_json(path, {"v": "new"})
        self.assertEqual(protect.load_json_or_default(path), {"v": "good"})
        leftovers = [n for n in os.listdir(self.dir) if n.endswith(".part")]
        self.assertEqual(leftovers, [])

    def test_creates_parent_dirs_and_arabic(self):
        path = self.p(os.path.join("sub", "deep", "s.json"))
        protect.atomic_write_json(path, {"عنوان": "ترجمة"})
        self.assertEqual(protect.load_json_or_default(path), {"عنوان": "ترجمة"})


class TestSafeLoad(ProtectBase):
    def test_corrupt_main_recovers_from_bak1(self):
        path = self.p("project.json")
        protect.atomic_write_json(path, {"v": 1})
        protect.atomic_write_json(path, {"v": 2})
        with open(path, "w") as fh:
            fh.write("{half-written")  # simulated crash mid-write
        data, src = protect.safe_load_json(path, default={})
        self.assertEqual((data, src), ({"v": 1}, "bak1"))

    def test_all_corrupt_returns_default_copy(self):
        path = self.p("project.json")
        protect.atomic_write_json(path, {"v": 1})
        protect.atomic_write_json(path, {"v": 2})
        for candidate in [path] + protect.backup_paths(path):
            if os.path.exists(candidate):
                with open(candidate, "w") as fh: fh.write("garbage{{{")
        default = {"fresh": True}
        data, src = protect.safe_load_json(path, default=default)
        self.assertEqual((data, src), ({"fresh": True}, "default"))
        data["fresh"] = False
        self.assertTrue(default["fresh"])  # caller default not mutated

    def test_missing_and_strict(self):
        data, src = protect.safe_load_json(self.p("nope.json"), default=[])
        self.assertEqual((data, src), ([], "default"))
        with self.assertRaises(OSError):
            protect.safe_load_json(self.p("nope.json"), strict=True)


class TestDiskRam(ProtectBase):
    def test_disk_space_ok_and_full(self):
        ok = protect.check_disk_space(self.dir, needed_bytes=1024)
        self.assertTrue(ok["ok"])
        self.assertGreater(ok["free"], 0)
        full = protect.check_disk_space(self.dir,
                                        needed_bytes=10 ** 18)
        self.assertFalse(full["ok"])
        self.assertEqual(full["code"], "disk-full")
        self.assertEqual(errors.entry_for(full["code"]).action, "free-disk")

    def test_disk_space_nonexistent_path_uses_ancestor(self):
        result = protect.check_disk_space(self.p("a/b/c/export.mp4"), 1)
        self.assertTrue(result["ok"])

    def test_ram_info_and_check(self):
        info = protect.ram_info()
        if sys.platform.startswith("linux"):
            self.assertGreater(info["total"], 0)
            self.assertGreater(info["available"], 0)
            self.assertTrue(protect.check_ram(1)["ok"])
            low = protect.check_ram(10 ** 18)
            self.assertFalse(low["ok"])
            self.assertEqual(low["code"], "memory")


class TestRunGuarded(ProtectBase):
    def test_success_and_failure_codes(self):
        ok = protect.run_guarded([sys.executable, "-c", "print('hi')"],
                                 timeout=30)
        self.assertEqual((ok["code"], ok["returncode"]), ("ok", 0))
        self.assertIn("hi", ok["stdout"])
        bad = protect.run_guarded(
            [sys.executable, "-c", "import sys; sys.exit(3)"], timeout=30)
        self.assertEqual((bad["code"], bad["returncode"]), ("tool-failed", 3))

    def test_missing_tool(self):
        result = protect.run_guarded(["frame-studio-no-such-tool-xyz"],
                                     timeout=5)
        self.assertEqual(result["code"], "tool-missing")

    def test_timeout_kills_hung_process(self):
        started = time.time()
        result = protect.run_guarded(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            timeout=1)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["code"], "timeout")
        self.assertLess(time.time() - started, 20)

    def test_shell_string_rejected(self):
        with self.assertRaises(ValueError):
            protect.run_guarded("echo hi")


class TestValidateAndSniff(ProtectBase):
    def _write(self, name, data):
        path = self.p(name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_validate_codes(self):
        self.assertEqual(protect.validate_video_input(
            self.p("gone.mp4"))["code"], "file-not-found")
        self.assertEqual(protect.validate_video_input(
            self.dir)["code"], "path-is-folder")
        self.assertEqual(protect.validate_video_input(
            self._write("notes.docx", b"x"))["code"], "unsupported-format")
        self.assertEqual(protect.validate_video_input(
            self._write("empty.mp4", b""))["code"], "empty-file")
        big = self._write("big.mp4", b"x" * 100)
        self.assertEqual(protect.validate_video_input(
            big, max_bytes=10)["code"], "too-big")
        self.assertTrue(protect.validate_video_input(big)["ok"])

    def test_sniff_real_containers(self):
        mp4 = self._write("a.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32)
        mkv = self._write("a.mkv", b"\x1a\x45\xdf\xa3" + b"\x00" * 32)
        wav = self._write("a.wav", b"RIFF\x24\x00\x00\x00WAVEfmt ")
        self.assertEqual(protect.sniff_file(mp4)["kind"], "mp4")
        self.assertEqual(protect.sniff_file(mkv)["kind"], "mkv-webm")
        self.assertEqual(protect.sniff_file(wav)["kind"], "wav")
        for path in (mp4, mkv, wav):
            self.assertEqual(protect.check_media_magic(path)["code"], "ok")

    def test_renamed_text_is_corrupt_media_exactly(self):
        fake = self._write("movie.mp4", b"this is just text, not a video")
        result = protect.check_media_magic(fake)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "corrupt-media")
        zipped = self._write("movie2.mp4", b"PK\x03\x04" + b"\x00" * 32)
        self.assertEqual(protect.check_media_magic(zipped)["code"],
                         "corrupt-media")

    def test_unknown_magic_not_condemned(self):
        odd = self._write("odd.mp4", bytes(range(256)) * 2)
        result = protect.check_media_magic(odd)
        self.assertTrue(result["ok"])
        self.assertEqual(result["code"], "unknown-magic")


class TestCrashGuard(ProtectBase):
    def test_crash_logged_scrubbed_with_recovery_note(self):
        log = self.p("crash.log")
        note = self.p("recovery-note.json")
        seen = []
        uninstall = protect.install_crash_guard(
            log, recovery_note_path=note,
            on_crash=lambda *a: seen.append(a))
        try:
            try:
                raise RuntimeError(
                    "boom key=AIzaSyDUMMYKEY1234567890abcdef")
            except RuntimeError:
                sys.excepthook(*sys.exc_info())
        finally:
            uninstall()
        with open(log, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("RuntimeError", text)
        self.assertNotIn("AIzaSyDUMMY", text)
        data = protect.load_json_or_default(note)
        self.assertEqual(data["type"], "RuntimeError")
        self.assertNotIn("AIzaSyDUMMY", data["message"])
        self.assertEqual(len(seen), 1)

    def test_uninstall_restores_previous_hook(self):
        before = sys.excepthook
        uninstall = protect.install_crash_guard(self.p("c.log"))
        self.assertIsNot(sys.excepthook, before)
        uninstall()
        self.assertIs(sys.excepthook, before)


class TestRecovery(ProtectBase):
    def test_write_read_clear(self):
        path = self.p("autosave.json")
        protect.write_recovery(path, {"cues": [1, 2]})
        data, stale = protect.read_recovery(path, max_age_seconds=3600)
        self.assertEqual(data["cues"], [1, 2])
        self.assertFalse(stale)
        self.assertTrue(protect.clear_recovery(path))
        data, stale = protect.read_recovery(path)
        self.assertIsNone(data)
        self.assertTrue(stale)

    def test_stale_detection(self):
        path = self.p("autosave.json")
        protect.atomic_write_json(path, {"cues": [],
                                         "_saved_at": time.time() - 99999})
        info = protect.detect_stale_recovery(path, max_age_seconds=3600)
        self.assertTrue(info["exists"])
        self.assertTrue(info["stale"])
        self.assertGreater(info["age_seconds"], 90000)
        # unknown age is never trusted as fresh
        protect.atomic_write_json(path, {"cues": []})
        self.assertTrue(protect.read_recovery(path)[1])

    def test_corrupt_recovery_is_absent_not_crash(self):
        path = self.p("autosave.json")
        with open(path, "w") as fh: fh.write("{{{")
        info = protect.detect_stale_recovery(path)
        self.assertFalse(info["exists"])


if __name__ == "__main__":
    unittest.main()
