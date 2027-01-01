# -*- coding: utf-8 -*-
"""MKV workshop tests. Pure tests always run; the ffmpeg fixture tests
skip gracefully when ffmpeg (or its lavfi source) is unavailable."""
import os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from native_studio import core, media, mkv

def _read(path, binary=False):
    with open(path, "rb" if binary else "r",
              **({} if binary else {"encoding": "utf-8"})) as f:
        return f.read()

BANNER = """Input #0, matroska,webm, from 'movie.mkv':
  Metadata:
    ENCODER         : Lavf63.16.100
    title           : My Movie
  Duration: 00:01:05.02, start: 0.000000, bitrate: 103 kb/s
  Chapters:
    Chapter #0:0: start 0.000000, end 30.500000
      Metadata:
        title           : Intro
    Chapter #0:1: start 30.500000, end 65.000000
      Metadata:
        title           : Main
  Stream #0:0[0x1]: Video: h264 (High), yuv420p, 1920x1080, 25 fps, 25 tbr
    Metadata:
      ENCODER         : Lavc libx264
  Stream #0:1(eng): Audio: aac (LC), 48000 Hz, stereo, fltp
    Metadata:
      title           : English Audio
  Stream #0:2(ara): Subtitle: subrip (srt) (default) (forced)
    Metadata:
      title           : Arabic Subs
  Stream #0:3: Subtitle: hdmv_pgs_subtitle (hearing impaired)
  Stream #0:4: Attachment: ttf
    Metadata:
      filename        : font.ttf
      mimetype        : application/x-truetype-font
At least one output file must be specified
"""

class TestParseBanner(unittest.TestCase):
    def test_tracks_chapters_metadata(self):
        info = mkv.parse_banner(BANNER)
        self.assertTrue(info["ok"])
        self.assertEqual(info["format"], "matroska,webm")
        self.assertAlmostEqual(info["duration"], 65.02)
        self.assertEqual(info["metadata"]["title"], "My Movie")
        self.assertEqual([c["title"] for c in info["chapters"]],
                         ["Intro", "Main"])
        self.assertAlmostEqual(info["chapters"][1]["start"], 30.5)
        v, a = info["tracks"][0], info["tracks"][1]
        self.assertEqual((v["kind"], v["codec"], v["width"], v["height"]),
                         ("video", "h264", 1920, 1080))
        self.assertEqual(v["fps"], 25.0)
        self.assertEqual((a["language"], a["title"], a["sample_rate"],
                          a["channels"]),
                         ("eng", "English Audio", 48000, "stereo"))
        subs = mkv.subtitle_tracks(info)
        self.assertEqual(len(subs), 2)
        self.assertTrue(subs[0]["default"] and subs[0]["forced"])
        self.assertEqual(subs[0]["language"], "ara")
        self.assertTrue(subs[1]["hearing_impaired"])
        self.assertFalse(subs[1]["default"])
        att = mkv.attachments(info)
        self.assertEqual(att[0]["filename"], "font.ttf")
        self.assertEqual(att[0]["mimetype"], "application/x-truetype-font")

    def test_garbage_banner(self):
        info = mkv.parse_banner("not a banner at all")
        self.assertFalse(info["ok"])
        self.assertEqual(info["error"], "probe-failed")
        self.assertEqual(info["tracks"], [])

    def test_language_normalization(self):
        for raw, want in (("ar", "ara"), ("Arabic", "ara"), ("ara", "ara"),
                          ("en", "eng"), ("FRA", "fra"), ("", "und"),
                          (None, "und"), ("klingon!", "und")):
            self.assertEqual(mkv.normalize_language(raw), want, raw)

class TestAssPresets(unittest.TestCase):
    def test_every_preset_header(self):
        for name in mkv.ASS_PRESETS:
            head = mkv.ass_header(name)
            self.assertIn("[V4+ Styles]", head)
            self.assertIn("Style: Default,", head)
            self.assertIn("[Events]", head)
            style = [l for l in head.splitlines()
                     if l.startswith("Style:")][0]
            # 23 fields in the ASS v4+ style format
            self.assertEqual(len(style.split(":", 1)[1].split(",")), 23, name)

    def test_custom_style_and_extra_styles(self):
        head = mkv.ass_header({"fontname": "Tahoma", "fontsize": 99},
                              extra_styles={"Speaker2": {"fontsize": 30}})
        self.assertIn("Style: Default,Tahoma,99,", head)
        self.assertIn("Style: Speaker2,Arial,30,", head)

    def test_unknown_preset_raises(self):
        with self.assertRaises(ValueError):
            mkv.ass_header("no-such-preset")

    def test_cues_to_ass_roundtrip(self):
        cues = [core.Cue(0.5, 2.0, "مرحبا\nبالعالم"), core.Cue(61.25, 63, "Hi")]
        text = mkv.cues_to_ass(cues, "arabic-big")
        self.assertIn("Dialogue: 0,0:00:00.50,0:00:02.00,Default,,0,0,0,,"
                      "مرحبا\\Nبالعالم", text)
        back = core.parse_ass(text)
        self.assertEqual(len(back), 2)
        self.assertAlmostEqual(back[1].start, 61.25, places=2)
        self.assertEqual(mkv.fmt_ass_time(3661.999), "1:01:02.00")

    def test_colour_helper(self):
        self.assertEqual(mkv.ass_colour(255, 255, 0), "&H0000FFFF")  # yellow
        self.assertEqual(mkv.ass_colour(255, 0, 0), "&H000000FF")    # red

class TestBuildCommand(unittest.TestCase):
    def test_mux_command_shape(self):
        subs = mkv._normalize_subs(
            [{"path": "a.srt", "language": "ar", "title": "عربي",
              "default": True, "forced": True},
             {"path": "b.srt", "language": "en", "default": True}],
            "ara", None, True, False, False)
        cmd = mkv.build_mux_command("ffmpeg", "in.mkv", subs, "out.mkv",
                                    existing_subtitles=1)
        joined = " ".join(cmd)
        self.assertIn("-map 0:v? -map 0:a? -map 0:s? -map 0:t?", joined)
        self.assertIn("-map 1:s", joined)
        self.assertIn("-map 2:s", joined)
        self.assertIn("-map_chapters 0", joined)
        self.assertIn("-c copy", joined)
        self.assertIn("language=ara", joined)
        self.assertIn("language=eng", joined)
        # first default wins (output sub 1), forced kept; second cleared
        self.assertIn("-disposition:s:1 default+forced", joined)
        self.assertIn("-disposition:s:2 0", joined)
        # existing track's default cleared without touching its forced flag
        self.assertIn("-disposition:s:0 -default", joined)
        self.assertEqual(cmd[-1], "out.mkv")

    def test_no_ffmpeg_degrades(self):
        with mock.patch.object(media, "ffmpeg", lambda: None):
            self.assertEqual(mkv.probe("x.mkv")["error"], "ffmpeg-needed")
            self.assertEqual(mkv.extract_subtitle("x.mkv", "y.srt"),
                             (False, "ffmpeg-needed"))
            self.assertEqual(mkv.mux_subtitles("x.mkv", "y.srt", "z.mkv"),
                             (False, "ffmpeg-needed"))

    def test_image_subtitle_refused(self):
        info = mkv.parse_banner(BANNER)
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "movie.mkv")
            open(fake, "wb").write(b"fake")
            with mock.patch.object(mkv, "probe", lambda p: info):
                ok, msg = mkv.extract_subtitle(
                    fake, os.path.join(d, "o.srt"), subtitle_index=1)
            self.assertEqual((ok, msg), (False, "image-subtitle-needs-ocr"))

# ------------------------------------------------------------ integration
@unittest.skipUnless(media.ffmpeg(), "ffmpeg not available")
class TestMkvFixture(unittest.TestCase):
    """Create a real MKV (lavfi video+audio, SRT, chapters, font
    attachment), mux new subtitles in, extract them back, roundtrip."""
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="frame-mkv-test-")
        d = cls.dir
        cls.subs = os.path.join(d, "subs.srt")
        with open(cls.subs, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,500 --> 00:00:02,000\nمرحبا بالعالم\n\n"
                    "2\n00:00:02,500 --> 00:00:04,000\nHello world\n")
        meta = os.path.join(d, "meta.txt")
        with open(meta, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\ntitle=Fixture\n[CHAPTER]\nTIMEBASE=1/1000\n"
                    "START=0\nEND=2500\ntitle=Intro Chapter\n[CHAPTER]\n"
                    "TIMEBASE=1/1000\nSTART=2500\nEND=5000\n"
                    "title=Second Chapter\n")
        font = os.path.join(d, "font.ttf")
        with open(font, "wb") as f:
            f.write(b"fakefontdata")
        cls.fixture = os.path.join(d, "fixture.mkv")
        cmd = [media.ffmpeg(), "-y", "-v", "error",
               "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=5",
               "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
               "-i", cls.subs, "-i", meta,
               "-map", "0:v", "-map", "1:a", "-map", "2:s",
               "-map_chapters", "3",
               "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-c:a", "aac",
               "-c:s", "srt",
               "-metadata:s:a:0", "language=eng",
               "-metadata:s:s:0", "language=ara",
               "-metadata:s:s:0", "title=Arabic Subs",
               "-disposition:s:0", "default+forced",
               "-attach", font,
               "-metadata:s:t", "mimetype=application/x-truetype-font",
               "-metadata:s:t", "filename=font.ttf",
               cls.fixture]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode != 0 or not os.path.isfile(cls.fixture):
            raise unittest.SkipTest("cannot build fixture: %s"
                                    % r.stderr.decode("utf-8", "replace")[-300:])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_probe_fixture(self):
        info = mkv.probe(self.fixture)
        self.assertTrue(info["ok"], info)
        kinds = [t["kind"] for t in info["tracks"]]
        self.assertEqual(kinds, ["video", "audio", "subtitle", "attachment"])
        sub = mkv.subtitle_tracks(info)[0]
        self.assertEqual((sub["codec"], sub["language"], sub["title"]),
                         ("subrip", "ara", "Arabic Subs"))
        self.assertTrue(sub["default"] and sub["forced"])
        self.assertEqual([c["title"] for c in info["chapters"]],
                         ["Intro Chapter", "Second Chapter"])
        self.assertEqual(mkv.attachments(info)[0]["filename"], "font.ttf")

    def test_mux_extract_roundtrip(self):
        d = self.dir
        new_srt = os.path.join(d, "new.srt")
        with open(new_srt, "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:03,000\nترجمة جديدة\n")
        out = os.path.join(d, "muxed.mkv")
        ok, msg = mkv.mux_subtitles(self.fixture, new_srt, out,
                                    language="ar", title="ترجمة جديدة",
                                    default=True)
        self.assertTrue(ok, msg)
        info = mkv.probe(out)
        subs = mkv.subtitle_tracks(info)
        self.assertEqual(len(subs), 2)
        # old track: default cleared, forced preserved; new track default
        self.assertFalse(subs[0]["default"])
        self.assertTrue(subs[0]["forced"])
        self.assertTrue(subs[1]["default"])
        self.assertEqual(subs[1]["language"], "ara")
        self.assertEqual(subs[1]["title"], "ترجمة جديدة")
        # chapters + attachment survived the remux
        self.assertEqual([c["title"] for c in info["chapters"]],
                         ["Intro Chapter", "Second Chapter"])
        self.assertEqual(len(mkv.attachments(info)), 1)
        # extract the new track back and compare content/timing
        back = os.path.join(d, "back.srt")
        ok, msg = mkv.extract_subtitle(out, back, subtitle_index=1)
        self.assertTrue(ok, msg)
        cues = core.parse_srt(_read(back))
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].text, "ترجمة جديدة")
        self.assertAlmostEqual(cues[0].start, 1.0, places=2)
        self.assertAlmostEqual(cues[0].end, 3.0, places=2)
        # original embedded track extracts too
        orig = os.path.join(d, "orig.srt")
        ok, msg = mkv.extract_subtitle(out, orig, subtitle_index=0)
        self.assertTrue(ok, msg)
        cues = core.parse_srt(_read(orig))
        self.assertEqual([c.text for c in cues],
                         ["مرحبا بالعالم", "Hello world"])

    def test_mux_ass_preset_and_extract(self):
        d = self.dir
        ass = os.path.join(d, "styled.ass")
        with open(ass, "w", encoding="utf-8") as f:
            f.write(mkv.cues_to_ass([core.Cue(0.5, 2.0, "مرحبا")],
                                    "grandpa-huge"))
        out = os.path.join(d, "ass_muxed.mkv")
        ok, msg = mkv.mux_subtitles(
            self.fixture, ass, out, language="ara", title="كبير",
            keep_existing_subtitles=False)
        self.assertTrue(ok, msg)
        info = mkv.probe(out)
        subs = mkv.subtitle_tracks(info)
        self.assertEqual(len(subs), 1)          # old track dropped
        self.assertEqual(subs[0]["codec"], "ass")
        back = os.path.join(d, "back.ass")
        ok, msg = mkv.extract_subtitle(out, back, subtitle_index=0)
        self.assertTrue(ok, msg)
        text = _read(back)
        self.assertIn("Style: Default,Tahoma,54,", text)  # preset survived
        self.assertIn("مرحبا", text)
        # converting that ASS track to SRT works as well
        srt = os.path.join(d, "back_from_ass.srt")
        ok, msg = mkv.extract_subtitle(out, srt, subtitle_index=0)
        self.assertTrue(ok, msg)
        self.assertIn("مرحبا", _read(srt))

    def test_extract_audio_and_attachment(self):
        d = self.dir
        audio = os.path.join(d, "audio.m4a")
        ok, msg = mkv.extract_audio(self.fixture, audio)
        self.assertTrue(ok, msg)
        self.assertGreater(os.path.getsize(audio), 0)
        wav = os.path.join(d, "audio.wav")
        ok, msg = mkv.extract_audio(self.fixture, wav)
        self.assertEqual((ok, msg), (True, "ok-reencoded"))
        font = os.path.join(d, "dumped.ttf")
        ok, msg = mkv.extract_attachment(self.fixture, font)
        self.assertTrue(ok, msg)
        self.assertEqual(_read(font, binary=True), b"fakefontdata")

    def test_refusals(self):
        d = self.dir
        # never overwrite the original
        self.assertEqual(mkv.mux_subtitles(self.fixture, self.subs,
                                           self.fixture),
                         (False, "output-is-input"))
        self.assertEqual(mkv.mux_subtitles(self.fixture, self.subs,
                                           os.path.join(d, "x.mp4")),
                         (False, "output-must-be-mkv"))
        self.assertEqual(mkv.extract_subtitle(
            self.fixture, os.path.join(d, "x.srt"), subtitle_index=9),
            (False, "no-subtitle-track"))
        self.assertEqual(mkv.probe(os.path.join(d, "nope.mkv"))["error"],
                         "file-not-found")

if __name__ == "__main__":
    unittest.main()
