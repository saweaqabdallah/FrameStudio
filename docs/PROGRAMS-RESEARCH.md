# Programs research — what to borrow (ideas only)

Researched 2027-01-01 for Frame Studio Native, at halwa's direction:
template other subtitle/video **programs** the way MKVToolNix templates
Matroska work — study them deeply, borrow the good UX/features, ranked.

## The legal rule (read first)

- **Ideas, workflows and UX patterns are borrowed. Code, assets, icons,
  text and preset files are not copied.** Everything implemented here is
  written from scratch in this repo's own style.
- Frame Studio Native is GPL-3.0-or-later (see `THIRD_PARTY_NOTICES.md`),
  which is *compatible* with studying GPL programs, but compatibility is
  not a reason to paste code: clean-room reimplementation keeps the
  codebase small, Win7-friendly and ours to explain.
- The one real dependency used is the **already-bundled FFmpeg**
  (GPL-3.0 Gyan build, documented in `THIRD_PARTY_NOTICES.md`), invoked
  as a separate process exactly like the rest of `native_studio/media.py`.
  No MKVToolNix binary is bundled or required.
- License notes below are a good-faith summary from the sources listed
  at the end, **not legal advice**. Re-check before redistributing
  anything from these projects.

## Our constraints (the filter every idea must pass)

1. **Old hardware first**: Windows 7, 2 GB RAM. Stream-copy beats
   re-encode; a probe must be one cheap process, not a library.
2. **Arabic-first, simple**: a feature that needs a manual is a feature
   grandpa won't use. Plain-language names, one obvious button.
3. **No ffprobe assumption**: the portable build treats ffprobe as
   optional (`native_studio/portable.py`), so probing parses the
   `ffmpeg -i` banner — ffmpeg is the one tool guaranteed bundled.
4. **Honest degradation**: no ffmpeg → editing still works, the MKV
   buttons explain themselves (same pattern as waveform/export today).

## The programs studied

| Program | What it is | License (summary) | The one idea worth stealing |
|---|---|---|---|
| **MKVToolNix** (mkvmerge/mkvextract/mkvpropedit/mkvinfo + GUI) | The reference Matroska workshop: mux, extract, edit track properties/chapters/attachments, all lossless | GPL v2 | The **track list as the centre of the screen**: every track a row with language, name, default/forced flags, tick to keep |
| **Subtitle Edit** | Full subtitle editor: waveform/spectrogram sync, 300+ formats, OCR, spell-check, Whisper, auto-translate | GPL (app); its `libse` library is BSD | **Fix-common-errors wizard**: find → preview list → fix, plus reading-speed (chars/sec) per line |
| **Aegisub** | ASS-native editor: styles, visual typesetting, karaoke, Lua automation | BSD-style (BSD-3/MIT/MPL parts; official builds GPLv2 due to bundled libs) | **Named style presets** + timing post-processor (lead-in/out, minimum gap) |
| **LosslessCut** | FFmpeg GUI for lossless trim/merge/remux, segments & chapters | GPL-2.0 | **Segments as first-class objects** with chapter/CSV/EDL import-export, and honest "cuts land on keyframes" labelling |
| **HandBrake** | Transcoder: device presets, queue, chapters, soft/burned subtitles | Mostly GPL-2.0 | **Presets named by purpose** ("for phone", "for TV") + a visible job queue |
| **Shutter Encoder** | FFmpeg front-end grouping hundreds of functions | GPL-3.0 | **Function picker grouped by job** in plain words ("without conversion": rewrap, replace audio, extract…) |
| **Buzz** | Offline Whisper transcription (files, mic, watch folder) | MIT | **Watch folder** + presentation window + transcript search/playback viewer |
| **WhisperDesktop** (Const-me) | Tiny Windows Whisper GUI, GPU via DirectCompute | MPL-2.0; unmaintained since 2023 | **First-run model wizard**: one screen, one decision, download, go. (Warning: `whisperdesktop.com` impersonates it — only the GitHub repo is official.) |
| **gMKVExtractGUI** | GUI over mkvextract/mkvinfo | Unlicense (public domain) | **Output filename patterns** (`{title}.{lang}.{codec}`), batch extraction, audio-delay written into the filename |
| **MediaInfo** | "What's inside this file" inspector | BSD-2-Clause | **Plain-language file report** grouped General/Video/Audio/Text/Chapters, copyable |
| **mpv** | Player with deep subtitle control | GPL-2.0-or-later (LGPL build possible) | **±0.1 s subtitle delay keys** (z/Z), preferred-language auto track choice, per-file memory |

Also considered and deprioritised: VLC (player, not editor — its
subtitle-delay/track menus confirm the mpv ideas), yt-dlp / OpenSubtitles
(network services, accounts and rights questions — wrong fit for an
offline grandpa app), Tesseract OCR of PGS/VobSub (real value, but heavy
for 2 GB; parked as a future tour, see below).

## Ranked borrow list

Ranked by (value to halwa/grandpa) ÷ (effort + risk on old hardware).

### 1. MKV track workshop — MKVToolNix + gMKVExtractGUI ✅ implemented this tour
Open an MKV/MP4, *see* its tracks (video/audio/subtitles/attachments,
language, title, default/forced), extract a subtitle or audio track,
and export a new MKV with our subtitles muxed in — stream copy, no
re-encode, chapters and font attachments preserved, language/title/
default/forced set properly. This is the single biggest gap: today a
video with embedded subtitles is a black box, and our finished SRT can
only travel as a sidecar file or burned-in.
→ `native_studio/mkv.py` + `tests/test_mkv.py` (this tour). UI wiring
(track list dialog, "حط الترجمة جوه الفيديو" export button) is the
natural next tour and deliberately not in this scope.

### 2. Fix-common-errors wizard — Subtitle Edit (partly exists)
`helpers.quality_report`/`fix_all` already cover overlaps, short/long
lines and reading speed. Borrow the *presentation*: a checklist dialog
("٣ مشاكل: تداخل، سطر طويل، سرعة قراءة") where each fix is previewed
and undoable, and a chars-per-second column that turns red. Cheap,
pure Python, high daily value.

### 3. ASS style presets — Aegisub ✅ presets implemented this tour
Named, ready styles (classic, big Arabic for grandpa, yellow cinema,
top-of-screen, elderly huge) instead of one hardcoded Arial in
`core.to_ass`. → `ASS_PRESETS` / `ass_header()` / `cues_to_ass()` in
`native_studio/mkv.py`. Later: a style picker with live preview, and
per-speaker styles (two colours for dialogue) — Aegisub's real power,
kept simple.

### 4. Honest lossless cutting + segment/chapter exchange — LosslessCut
We re-encode cuts today (accurate, slow). Offer the LosslessCut choice
explicitly: "قص سريع بدون إعادة ترميز (ممكن يبدأ قبل النقطة بشوية)"
vs accurate. Plus export/import cut lists as chapters/CSV so work can
move between programs. Medium effort, big speed win on old PCs.

### 5. Purpose-named export presets + queue — HandBrake / Shutter Encoder
Replace codec talk with jobs: "للموبايل", "لليوتيوب", "حط الترجمة
جوه MKV", "طلّع الصوت بس". A small queue so grandpa can line up three
videos and walk away. Mostly UI over existing export paths.

### 6. Timing post-processor + shot-change snap — Aegisub / Subtitle Edit
Lead-in/lead-out padding, minimum gap between cues, snap cue edges to
scene cuts (ffmpeg scene detection on keyframes only — cheap). Makes
auto-transcribed timings feel professional. Pure Python + one ffmpeg
pass; do after #2.

### 7. "What's inside this file?" panel — MediaInfo / mkvinfo
One button showing the probe result from #1 in plain Arabic, with
"انسخ التقرير" for sending to halwa when something won't play.
Nearly free once `mkv.probe()` exists.

### 8. Watch folder + presentation window — Buzz
Drop a video in a folder → transcribed automatically; and a big-text
window showing the current line (lessons, mosque talks, grandpa
reading along). Watch folder is small; presentation window is a
delight feature, not a need.

### 9. Subtitle delay ±0.1 s + preferred language — mpv
During preview: two keys/buttons shift all cues by 0.1 s live, and the
app remembers "Arabic first" when a file has several subtitle tracks
(uses #1's probe). Tiny, but it's the fix everyone reaches for.

### 10. Filename patterns for extracted/exported files — gMKVExtractGUI
`{name}.{lang}.srt`, `{name} - مترجم.mkv` — predictable names instead
of `output (2).mkv`. Small helper, prevents overwriting originals.

### Parked / not borrowing
- **OCR of image subtitles (PGS/VobSub)** — Subtitle Edit does it well;
  Tesseract + Arabic data is heavy and error-prone on 2 GB. Our probe
  *detects* image tracks and says so honestly ("دي ترجمة صورة، محتاجة
  OCR") instead of failing silently. Revisit if halwa hits real files.
- **300-format conversion, karaoke/Lua automation, typesetting drag
  tools** — power-user depth that fights the simple Arabic UI.
- **GPU transcription** (WhisperDesktop/Buzz) — the target PC's Radeon
  HD and Win7 rule it out; CPU whisper.cpp/Vosk already cover us.
- **Online subtitle search / auto-translate services** — accounts,
  network, rights; offline-first is the product.

## What this tour implemented (Tour 2, backend only)

`native_studio/mkv.py`, stdlib-only, no UI edits, using bundled ffmpeg:

- `probe(path)` — parse `ffmpeg -i` stderr (no ffprobe): tracks
  (kind/codec/language/title/default/forced/hearing-impaired/details),
  chapters, duration, format, attachments.
- `extract_subtitle(...)` — embedded track → `.srt`/`.ass`
  (stream-copy when the codec already matches, so ASS styles survive
  byte-for-byte; image subtitles refused with a clear code).
- `extract_audio(...)` — audio track → file (copy first, re-encode
  fallback), `extract_attachment(...)` — fonts/covers out.
- `mux_subtitles(...)` — new MKV: video/audio/existing subtitles/
  attachments stream-copied, chapters via `-map_chapters`, new
  subtitle track(s) with language/title/default/forced/hearing-impaired
  flags; clearing another track's default preserves its forced flag.
- `ASS_PRESETS`, `ass_header()`, `cues_to_ass()` — style templates.
- Everything returns honest error codes (`ffmpeg-needed`, …) and
  degrades gracefully when ffmpeg is absent; tests skip the same way.

Attachments note: ffmpeg maps Matroska attachments as `Attachment`
streams (`-map 0:t?`); muxing keeps them (fonts keep ASS looking
right), and `-dump_attachment` extracts them. Data streams (e.g.
timed ID3) are intentionally *not* mapped — they are the usual reason
a naive `-map 0` remux fails, and they carry nothing grandpa needs.

## Sources (checked 2027-01-01)

- MKVToolNix: https://mkvtoolnix.com/ ·
  https://freewarecatalog.com/programs/mkvtoolnix/
- Subtitle Edit: https://subtitleedit.org/ ·
  https://dbotmaker.io/review/subtitle-edit
- Aegisub: https://www.linuxlinks.com/Aegisub/ ·
  https://licitpro.fr/en/resource/aegisub
- LosslessCut: https://github.com/mifi/lossless-cut
- HandBrake: https://handbrake.fr/features.php
- Shutter Encoder: https://github.com/paulpacifico/shutter-encoder ·
  https://www.ghacks.net/2020/04/23/edit-convert-and-encode-videos-audio-and-images-with-shutter-encoder/
- Buzz: https://github.com/chidiwilliams/buzz
- WhisperDesktop: https://github.com/Const-me/Whisper
- gMKVExtractGUI: https://github.com/Gpower2/gMKVExtractGUI
- MediaInfo: https://en.wikipedia.org/wiki/MediaInfo
- mpv subtitle behaviour: https://www.nuanyue.com/guides/iina-subtitle-configuration-guide/
- FFmpeg MKV subtitle muxing practice:
  https://www.suubbs.com/add-subtitles-to-mkv ·
  https://mediacoding.dev/library/mux-soft-subtitles-into-mp4-and-mkv-with-ffmpeg
