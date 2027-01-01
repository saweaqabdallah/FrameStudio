# -*- coding: utf-8 -*-
import json, os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import portable, helpers


class PortableTests(unittest.TestCase):
    def setUp(self):
        portable._STATE.clear()
        self.tmp = tempfile.mkdtemp(prefix="fs-portable-")
        os.makedirs(os.path.join(self.tmp, "App", "native_studio"))
        open(os.path.join(self.tmp, "portable.txt"), "w").close()
        os.environ["FRAME_STUDIO_ROOT"] = self.tmp

    def tearDown(self):
        os.environ.pop("FRAME_STUDIO_ROOT", None)
        portable._STATE.clear()

    def test_data_inside_root(self):
        d = portable.data_dir()
        self.assertEqual(d, os.path.join(self.tmp, "Data"))
        for sub in ("cache", "logs", "tmp", "autosave"):
            self.assertTrue(os.path.isdir(os.path.join(d, sub)))
        self.assertFalse(portable.data_fallback_used())

    def test_readonly_fallback(self):
        # Windows-appropriate: chmod/read-only bits do not block writes
        # there (and os.geteuid does not exist). A regular FILE named
        # Data blocks folder creation on every OS, incl. Windows.
        with open(os.path.join(self.tmp, "Data"), "w") as fh:
            fh.write("blocked")
        d = portable.data_dir(environ={"FRAME_STUDIO_ROOT": self.tmp,
                                   "LOCALAPPDATA": self.tmp + "-fb"})
        self.assertTrue(portable.data_fallback_used())
        self.assertIn("FrameStudio", d)

    def test_tokens_roundtrip_and_relink(self):
        d = portable.data_dir()
        f = os.path.join(d, "movie.mp4")
        open(f, "wb").close()
        tok = portable.tokenize(f)
        self.assertTrue(tok.startswith("${DATA}/"))
        self.assertEqual(portable.detokenize(tok), f)
        # drive-letter change: stored absolute path gone, relink finds name
        self.assertEqual(portable.relink("Z:\\old\\movie.mp4"), f)

    def test_atomic_json_bak_and_schema(self):
        d = portable.data_dir()
        p = os.path.join(d, "settings.json")
        portable.atomic_write_json(p, {"a": 1})
        portable.atomic_write_json(p, {"a": 2})
        self.assertEqual(portable.read_json(p), {"a": 2})
        self.assertEqual(portable.read_json(p + ".bak"), {"a": 1})
        s = helpers.Settings(d)
        s.set("theme", "dark")
        raw = json.load(open(p, encoding="utf-8"))
        self.assertEqual(raw["schema_version"], portable.SCHEMA_VERSION)
        self.assertEqual(raw["theme"], "dark")

    def test_settings_preserve_unknown_and_recent_tokens(self):
        d = portable.data_dir()
        portable.atomic_write_json(os.path.join(d, "settings.json"),
                                   {"future_key": 7, "schema_version": 1})
        s = helpers.Settings(d)
        self.assertEqual(s.get("future_key"), 7)
        vid = os.path.join(d, "v.mp4"); open(vid, "wb").close()
        s.add_recent(vid)
        self.assertTrue(s.data["recent"][0].startswith("${DATA}"))
        self.assertEqual(s.recent_existing(), [vid])

    def test_prune_and_rotate(self):
        d = portable.data_dir()
        cache = os.path.join(d, "cache")
        for i in range(5):
            p = os.path.join(cache, "f%d" % i)
            with open(p, "wb") as fh:
                fh.write(b"x" * 1000)
            os.utime(p, (time.time() - 100 + i, time.time() - 100 + i))
        removed = portable.prune_cache(cache, cap_bytes=2500)
        self.assertGreaterEqual(removed, 3)
        logs = os.path.join(d, "logs")
        with open(os.path.join(logs, "errors.log"), "wb") as fh:
            fh.write(b"x" * 2000)
        self.assertTrue(portable.rotate_logs(logs, max_bytes=1000))
        self.assertTrue(os.path.isfile(os.path.join(logs, "errors.log.1")))

    def test_self_check_missing_and_cached(self):
        r = portable.self_check({"ffmpeg": None, "ffprobe": None, "ffplay": None})
        self.assertFalse(r["ok"])
        self.assertIn("missing-ffmpeg", r["problems"])
        r2 = portable.self_check({"ffmpeg": None, "ffprobe": None, "ffplay": None})
        self.assertTrue(r2["cached"])


if __name__ == "__main__":
    unittest.main()
