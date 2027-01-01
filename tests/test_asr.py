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
