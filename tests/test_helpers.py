# -*- coding: utf-8 -*-
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import core, helpers, media

class TestDrop(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for name in ("movie.mp4", "movie.ar.srt", "other.srt", "notes.docx", "clip.mkv"):
            open(os.path.join(self.dir, name), "w").close()
    def p(self, n): return os.path.join(self.dir, n)
    def test_classify(self):
        self.assertEqual(helpers.classify_path(self.p("movie.mp4")), "video")
        self.assertEqual(helpers.classify_path(self.p("movie.ar.srt")), "sub")
        self.assertEqual(helpers.classify_path(self.dir), "folder")
        self.assertEqual(helpers.classify_path(self.p("notes.docx")), "other")
    def test_pair_by_name(self):
        plan = helpers.plan_drop([self.p("other.srt"), self.p("movie.mp4"), self.p("movie.ar.srt")])
        self.assertEqual(plan["video"], self.p("movie.mp4"))
        self.assertEqual(plan["sub"], self.p("movie.ar.srt"))
    def test_folder_and_unsupported(self):
        plan = helpers.plan_drop([self.dir])
        self.assertTrue(plan["video"].endswith(".mkv") or plan["video"].endswith(".mp4"))
        self.assertIsNotNone(plan["sub"])
        plan2 = helpers.plan_drop([self.p("notes.docx")])
        self.assertEqual(plan2["unsupported"], [self.p("notes.docx")])
        self.assertIsNone(plan2["video"])

class TestSettingsCache(unittest.TestCase):
    def test_settings_recent_portable(self):
        d = tempfile.mkdtemp()
        s = helpers.Settings(d); s.set("theme", "dark"); s.add_recent("/tmp/a.mp4")
        s2 = helpers.Settings(d)
        self.assertEqual(s2.get("theme"), "dark")
        self.assertEqual(s2.get("recent")[0], "/tmp/a.mp4")
        self.assertTrue(helpers.is_portable(["--portable"]))
        # portable root via env: Data/ inside root (App/Data layout)
        from native_studio import portable
        root = tempfile.mkdtemp()
        open(os.path.join(root, "portable.txt"), "w").close()
        os.environ["FRAME_STUDIO_ROOT"] = root
        portable._STATE.clear()
        try:
            self.assertTrue(helpers.is_portable([]))
            self.assertEqual(helpers.data_dir([]), os.path.join(root, "Data"))
        finally:
            os.environ.pop("FRAME_STUDIO_ROOT", None)
            portable._STATE.clear()
    def test_cache_roundtrip_and_invalidate(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "v.mp4")
        with open(f, "wb") as fh: fh.write(b"x" * 100)
        c = helpers.Cache(d); c.put_peaks(f, [0.1, 0.9], 12.0)
        peaks, dur = c.get_peaks(f)
        self.assertEqual((len(peaks), dur), (2, 12.0))
        with open(f, "wb") as fh: fh.write(b"y" * 200)
        self.assertIsNone(c.get_peaks(f))  # size changed -> new key
        c.put_thumb(f, b"\x89PNGdata"); self.assertEqual(c.get_thumb(f), b"\x89PNGdata")
        c.put_thumb(f, b"\xff\xd8jpegdata"); self.assertEqual(c.get_thumb(f), b"\xff\xd8jpegdata")
        self.assertIsNone(c.get_duration(f))
        c.put_duration(f, 42.5); self.assertEqual(c.get_duration(f), 42.5)
        with open(f, "wb") as fh: fh.write(b"z" * 300)
        self.assertIsNone(c.get_duration(f))  # changed file -> cache miss

class TestQuality(unittest.TestCase):
    def test_score_and_fix(self):
        cues = [core.Cue(0, 2, "أهلًا بيك"), core.Cue(1.5, 2.0, "x" * 60),
                core.Cue(5, 5.3, "قصير"), core.Cue(8, 10, "")]
        rep = helpers.quality_report(cues)
        self.assertLess(rep["score"], 100)
        self.assertGreaterEqual(rep["issues"]["overlap"], 1)
        fixed, changed = helpers.fix_all(cues)
        self.assertGreater(changed, 0)
        self.assertTrue(all(c.text.strip() for c in fixed))
        for i in range(1, len(fixed)):
            self.assertGreaterEqual(fixed[i].start, fixed[i-1].end - 0.001)
        for c in fixed:
            for line in c.text.split("\n"):
                self.assertLessEqual(len(line), 44)
        self.assertGreater(helpers.quality_report(fixed)["score"], rep["score"])
    def test_scrub_and_report_no_key_no_cues(self):
        d = tempfile.mkdtemp()
        helpers.log_error(d, "failed api_key=AIzaSyDUMMYKEY1234567890 cue text here")
        rep = helpers.error_report(d, "1.0", {"theme": "light"})
        self.assertNotIn("AIzaSyDUMMY", rep)
        self.assertIn("Frame Studio Native 1.0", rep)
    def test_i18n_themes_digits(self):
        self.assertEqual(helpers.tr("en", "export"), "Export subtitles")
        self.assertIn("صدّر", helpers.tr("ar", "step3"))
        self.assertEqual(helpers.arabic_digits(48), "٤٨")
        self.assertIn("dark", helpers.THEMES)
        self.assertIn("studio", helpers.THEMES)
        self.assertEqual(helpers.DEFAULT_SETTINGS["theme"], "studio")
        self.assertEqual(helpers.THEMES["studio"]["primary"], "#8B7CF6")
    def test_filmstrip_plan_and_cache(self):
        from native_studio import media
        self.assertEqual(len(media.filmstrip_plan(12)), 8)
        self.assertEqual(len(media.filmstrip_plan(1800)), 16)
        self.assertEqual(len(media.filmstrip_plan(1800, cap=8)), 8)
        self.assertEqual(media.filmstrip_plan(0), [])
        d = tempfile.mkdtemp(); v = os.path.join(d, "v.mp4")
        open(v, "wb").write(b"x")
        c = helpers.Cache(d)
        frames = [(1.0, b"\xff\xd8fake"), (2.0, b"\xff\xd8fake2")]
        self.assertTrue(c.put_filmstrip(v, frames))
        self.assertEqual(c.get_filmstrip(v), frames)

if __name__ == "__main__":
    unittest.main()

class TestBatch(unittest.TestCase):
    def test_batch_plan_pairs(self):
        d = tempfile.mkdtemp()
        for n in ("a.mp4", "a.srt", "b.mkv", "c.mp4", "c.ar.srt", "x.docx"):
            open(os.path.join(d, n), "w").close()
        plan = helpers.batch_plan(d)
        self.assertEqual(len(plan), 3)
        by = dict((os.path.basename(v), os.path.basename(s) if s else None) for v, s in plan)
        self.assertEqual(by["a.mp4"], "a.srt")
        self.assertEqual(by["c.mp4"], "c.ar.srt")


class TestMediaFast(unittest.TestCase):
    def test_streaming_peaks_and_frame_on_sample(self):
        sample = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "sample", "sample.mp4")
        if not media.ffmpeg() or not os.path.isfile(sample):
            self.skipTest("ffmpeg/sample unavailable")
        dur = media.probe_duration(sample)
        self.assertGreater(dur, 0)
        peaks = media.extract_peaks(sample, dur, 90)
        self.assertTrue(0 < len(peaks) <= 90)
        self.assertTrue(all(0.0 <= p <= 1.0 for p in peaks))
        jpg = media.extract_frame(sample, 0.5, 480)
        self.assertTrue(jpg and jpg[:2] == b"\xff\xd8")
