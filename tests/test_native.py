# -*- coding: utf-8 -*-
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import core

SRT = "1\n00:00:01,000 --> 00:00:03,500\nأهلًا بيك في استوديو الترجمة\n\n2\n00:00:04,000 --> 00:00:06,000\nHello world\n"

class TestCore(unittest.TestCase):
    def test_parse_srt_arabic(self):
        cues = core.parse_subtitles(SRT, "a.srt")
        self.assertEqual(len(cues), 2); self.assertIn("أهلًا", cues[0].text)
        self.assertAlmostEqual(cues[0].end, 3.5)
    def test_roundtrip_formats(self):
        cues = core.parse_srt(SRT)
        for fmt in ("srt", "vtt", "ass", "txt"):
            out = core.export_subtitles(cues, fmt)
            self.assertTrue(out.strip())
            back = core.parse_subtitles(out, "x." + fmt)
            if fmt != "txt":
                self.assertEqual(len(back), 2)
                self.assertAlmostEqual(back[1].start, 4.0, places=2)
    def test_vtt_ass_parse(self):
        v = core.parse_subtitles("WEBVTT\n\n00:01.000 --> 00:02.000\nHi\n", "a.vtt")
        self.assertEqual(v[0].text, "Hi")
        a = core.parse_subtitles("[Events]\nDialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,مرحبا\\Nبالعالم\n", "a.ass")
        self.assertIn("\n", a[0].text)
    def test_split_merge(self):
        c = core.Cue(0, 4, "one two three four")
        a, b = core.split_cue(c, 2.0)
        self.assertEqual((a.end, b.start), (2.0, 2.0))
        self.assertEqual(core.merge_cues(a, b).text, "one two three four")
    def test_organize_long_arabic(self):
        long = " ".join(["كلمة"] * 60)
        out = core.organize_cues([core.Cue(0, 20, long)])
        self.assertGreater(len(out), 1)
        for c in out: self.assertLessEqual(len(c.text.replace("\n", " ")), 90)
        for i in range(1, len(out)): self.assertGreaterEqual(out[i].start, out[i-1].end - 0.001)
    def test_cuts_and_shift(self):
        segs = core.kept_segments([(3, 6)], 9.0)
        self.assertEqual(segs, [(0.0, 3.0), (6.0, 9.0)])
        shifted = core.shift_cues_through_cuts([core.Cue(6.5, 8, "blue")], segs)
        self.assertAlmostEqual(shifted[0].start, 3.5)
        keep = core.kept_segments([(2, 5)], 9.0, keep_only=True)
        self.assertEqual(keep, [(2.0, 5.0)])
    def test_vad_timing(self):
        # 9s: speech 0-3, silence 3-6, speech 6-9 (900 peaks)
        peaks = [0.5] * 300 + [0.0] * 300 + [0.5] * 300
        sil = core.silence_ranges(peaks, 9.0)
        self.assertTrue(any(a <= 3.1 and b >= 5.9 for a, b in sil))
        cues = [core.Cue(0.5, 3.5, "a"), core.Cue(6.5, 8.5, "b")]
        new, changed = core.improve_time_codes(cues, peaks, 9.0, window=1.5)
        self.assertEqual(changed, 2)
        self.assertLess(new[0].start, 0.2); self.assertAlmostEqual(new[0].end, 3.0, delta=0.15)
    def test_project_json(self):
        s = core.project_to_json("v.mp4", [core.Cue(1, 2, "x")], [(3, 4)], True)
        v, cues, cuts, keep = core.project_from_json(s)
        self.assertEqual((v, len(cues), cuts, keep), ("v.mp4", 1, [(3, 4)], True))
    def test_peaks(self):
        import array
        p = core.peaks_from_pcm(array.array("h", [0, 16384, -32768, 100] * 100), 10)
        self.assertTrue(p and max(p) > 0.9)

if __name__ == "__main__":
    unittest.main()
