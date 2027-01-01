# Changelog / سجل التغييرات

All notable changes to Frame Studio Native are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.4.7] — 2027-01-01 — ASR speed/protection/MKV tours
### Added
- Gemini hardening: retry/backoff+jitter, exact HTTP error-body
  discrimination, proxy/timeout Arabic codes, atomic DPAPI key save,
  consent copy + consent-per-project, model-pack SHA verification,
  zip-bomb/slip guards, download resume, pack checker/uninstall.
- Speed: parallel Gemini chunks (cap 3, ~3x on mock benchmark),
  silence gate skips silent chunks, ASR result cache, whisper
  threads/quant preference, quality labels أفضل/متوازن/مسودة سريعة,
  engine order Gemini > Whisper > TinyASR (experiment, off) > Vosk.
- Groq Whisper BYO-key adapter (separate DPAPI key, consent).
- MKV workshop backend: probe tracks/chapters/attachments without
  ffprobe, extract subtitle/audio/attachment, mux subtitles into
  MKV (flags/language/chapters preserved), ASS style presets.
- Protection: 44-code exact error recognizer (Arabic cause+fix),
  scrubbed copy-report, atomic writes with backup rotation, safe
  JSON recovery, disk/RAM checks, guarded subprocess, media magic
  sniff, crash guard wired at startup.
- Separate model packs: Whisper Tiny/Base + Vosk Arabic drop-in
  zips for Data/models with Arabic README + SHA256SUMS.
### Notes
- TinyASR: researched (Apache-2.0, ar-EG, ~32MB) but not built/run
  yet — Win7 build path + Egyptian accuracy unproven, engine off.
- Real Win7 verification still pending (Grandpa's PC).

## [1.4.6] — 2027-01-01 — First-launch fix (Setup ready wait 90s)
### Fixed
- Setup launch-after-install now waits up to 90s (was 30s) for the
  app ready-file: on halwa's Win10 first launch the program opened
  but Setup had already shown an error dialog. Slow first starts
  (old disks, antivirus scan) no longer look like failures.
- App signals readiness explicitly (FRAME_STUDIO_READY_FILE) once
  the window is up (Qt and Tk fallback); any startup failure is
  logged to Data/logs/launch-error.log and shown in an Arabic
  dialog instead of failing silently.
- Portable rebuilt from current code (1.4.5 portable was the 1.4.4
  standalone payload); version strings aligned at 1.4.6 everywhere
  (app, Setup, installer config, portable).

## [1.4.5] — 2027-01-01 — Professional distribution
### Added
- Custom Arabic RTL Setup (per-user, no admin, ~64MB solid-Zstd
  payload): shortcuts, launch-after-install, clean uninstall that
  preserves Data/. Portable + Source zips + SHA256SUMS trio.
- Distribution docs/audit, Inno Setup alternative config, release
  workflow draft. Real Win7 verification still pending.

## [1.4.3] — 2027-01-01 — Tester fixes tour 3 (key/Tk/Vosk docs)
### Fixed
- Gemini key on Windows now DPAPI-encrypted (crypt32, Win7-safe,
  per-user) in Data/config.json; plaintext legacy still read and
  migrated on save. Key dialog + README warn in Arabic: never share
  the Data folder.
- Tk fallback autosave moved from beside the app into
  Data/autosave/project.json (legacy file still loaded); failure is
  surfaced in the status bar instead of swallowed.
- Vosk: lib discovery also checks pip `vosk` package; README corrected
  (library bundled portable, Arabic model 318MB once — not ~50MB).

## [1.4.2] — 2027-01-01 — Tester fixes tour 2 (atomic models)
### Fixed
- Model downloads are atomic: stream to `.part`, verify size +
  SHA-256, rename; failed/short/mismatched downloads are deleted and
  never look installed. Whisper finder ignores `.part` and <10MB
  stubs; imported `.bin` copied via `.part` with size sanity; Vosk
  zip removed after successful extract.

## [1.4.1] — 2027-01-01 — Tester fixes tour 1 (P1 + privacy)
### Fixed
- `test_readonly_fallback` no longer calls Unix-only `os.geteuid()`
  (errored on Windows) nor relies on chmod; a file named Data blocks
  creation on every OS, exercising the real fallback path.
- ASR temp WAVs (Gemini/Whisper/Vosk) always deleted in `finally` —
  extracted private audio no longer lingers in Data/tmp.
- Gemini with unknown duration now probes first and, if still
  unknown, returns Arabic `duration-unknown` instead of silently
  transcribing only the first 120 seconds.

## [1.4.0] — 2027-01-01 — UX flows tour 3 (modern look complete)
### Added
- Step pill (١ افتح ← ٢ اسمع واكتب ← ٣ صدّر) highlighting current step;
  search no-results state; drag-over dashed stage highlight + fade;
  Ctrl+Y redo, Ctrl+/ and F1 open shortcuts sheet; responsive down to
  920px (secondary controls hide, stage shrinks) for small Win7 screens.

## [1.3.9] — 2027-01-01 — Simple animations tour 2
### Added
- Fade-in for toast/tab panels, cue highlight pulse (6 steps, stops),
  filmstrip hover frame + time, progress shimmer while busy, button
  pressed dip. Settings toggle; lite mode disables all motion;
  no idle timers, effects removed after finishing (Win7-safe).

## [1.3.8] — 2027-01-01 — Modern polish tour 1
### Changed
- Design tokens (spacing/radius/type) in helpers.DESIGN; button
  pressed/disabled/hover, tooltip, menu-disabled, scrollbar-hover and
  input-disabled states; Arabic tooltips on every main control;
  Tahoma-safe symbols only. No function change.

## [1.3.7] — 2027-01-01 — Extraction slimming A1 (Round 5)

### Changed
- Dropped ffprobe.exe (106MB unpacked): duration now via ffmpeg
  banner (ffprobe still used if user drops one in tools/).
- Trimmed unused Qt Svg/ANGLE DLLs (Network kept: single-instance),
  trimmed python38.zip stdlib (test/idle/tkinter/...), zip
  compression level 9. No UPX. Models stay out of main zip.
- Shared-ffmpeg modern build checked: Gyan full-shared URL 404,
  BtbN master imports Win8/10 functions (rejected earlier), so
  static essentials ffmpeg+ffplay remain the Win7-safe choice.

## [1.3.6] — 2027-01-01 — Whisper offline (Round 4)

### Added
- Self-built whisper.cpp whisper-cli.exe (llvm-mingw, no AVX2,
  SSE4.2, static, subsystem 6.0, UCRT forwarders bundled) in
  App/tools. Models tiny-q5_1 (31MB) / base-q5_1 (57MB) download
  or import into Data/models with SHA-256 pinned; never main zip.
- B0 Wine test Egyptian fixture: both transcribe offline with
  organized cues; slow on no-AVX2 shared CPU (7.5s audio ~55-70s
  under Wine), draft Arabic quality. Gemini stays primary,
  Whisper/Vosk offline fallbacks. faster-whisper rejected
  (Python 3.8/Win7 unsuitable, heavy RAM).

## [1.3.5] — 2027-01-01 — Vosk offline (Round 3)

### Added
- Bundled libvosk.dll (Win7-clean subsystem 5.2, msvcrt) in
  App/tools/vosk via ctypes wrapper, no cffi/requests deps.
- Arabic Egyptian model ar-mgb2-0.4 (318MB zip, SHA-256 pinned)
  downloads/imports into Data/models with consent + size shown;
  never in main zip. Word timestamps -> organized cues,
  preview replace/append/undo, Arabic errors.
- B0 offline test: Egyptian TTS fixture transcribed offline,
  WER ~60% (draft quality, honest), ~700MB RAM, realtime-ish.
  Gemini remains primary; Vosk is offline fallback draft.

## [1.3.4] — 2027-01-01 — Gemini speech really works (Round 2)

### Fixed
- Gemini replies are parsed/repaired (fences, wrappers, alt keys,
  MM:SS times, trailing commas) and never silently dropped: an
  unparseable reply retries strict, then names the error in Arabic.
- 2-minute chunks overlap 2s with boundary dedupe; Egyptian verbatim
  prompt; model fallback flash-lite -> flash; key test button;
  Arabic errors for key/quota/network/TLS/model/no-speech.
- Verified real audio via secure connector: Egyptian fixture
  transcribed near-truth; no-speech sample returns valid empty.
  B0 human-truth fixtures in docs/ASR-FIXTURES.md.

## [1.3.3] — 2027-01-01 — Full modern web design in the standalone exe

### Added
- Full design parity with the old modern web version, not just colors:
  web topbar (logo, project name, open/export/AI/lite/language actions),
  big stage preview with overlay subtitle and web empty state, transport
  card (prev/next cue, ±0.1s, round play, seek, speed, loop cue), cut
  bar card, timeline card with zoom + filmstrip + waveform, pill tabs
  (quality / tools / stats / subtitle style presets), and rich cue
  cards (index chip, start→end, duration, CPS chip, two-line text).
- Cue search filter, redo, shift-all, sort, fix-all and style presets
  wired in the panels; responsive narrow-window behaviour at 1024x600.
- Scrub debounce 100ms with instant nearest keyframe, exact frame
  follows; preview proxy capped at 720px wide.

## [1.3.2] — 2027-01-01 — Fix: glitchy after opening a video

### Fixed
- Menus (أدوات أكثر / مساعدة / آخر فيديوهات) are clamped on-screen:
  on RTL Windows they could pop up off-screen as an invisible modal
  grab, so nothing would open. Opening a video now ends the guided
  tour, the welcome dialog never traps a user who already opened a
  video, and Esc/click-outside closes the tour.
- Errors open a direct Arabic dialog with a «نسخ التقرير» button —
  never a toast dead-ending at the Help tab. Worker errors use it too.
- Filmstrip extraction is delayed/serialized after probe+thumbnail
  (no 3x ffmpeg pile-up on 2GB), capped at 12 frames (8 lite), and
  strip painting reuses cached scaled pixmaps.

## [1.3.1] — 2027-01-01 — Web-version modern look in the exe

### Changed
- **Studio theme (default)**: the standalone exe now wears the modern
  web-version look — deep navy panels, violet gradient primary, cyan
  accent export button, card-style cue rows with violet selection,
  gradient-look title, dark drop-zone home. Light/dark themes remain
  in Settings («استوديو (شكل الويب)» / فاتح / غامق); existing installs
  switch to the studio look once and can switch back. Portable layout
  and bundled tools unchanged.
- **Filmstrip keyframes**: modern thumbnail strip under the seek bar
  (<=16 frames, 8 in lite; 160px JPEG, background once per video,
  cached in `Data/cache`, no full decode). Scrubbing shows the nearest
  keyframe instantly, accurate frame follows debounced. Preview frame
  extraction fixed for full-range YUV (`format=yuvj420p`).

## [1.3.0] — 2027-01-01 — Fully portable (Phase 1)

### Added
- **Truly portable package**: `FrameStudio.exe` + `App\` + `Data\`
  (PortableApps-style separation, marker pre-shipped). Extract anywhere,
  double-click, installs nothing; delete folder = uninstall. All writes
  go to `Data\`; read-only folder falls back to `%LOCALAPPDATA%\FrameStudio`
  with an Arabic notice. Relative `${DATA}/${APP}` path tokens + relink,
  atomic settings with `.bak` + schema_version, cache cap 200MB prune,
  logs 5x1MB scrubbed, per-Data single instance with file forwarding.
- **FFmpeg/ffplay/ffprobe bundled** (Gyan 9.1 essentials static, GPLv3):
  playback/cut/export work with zero downloads — no more «نزّل ffplay».
  Win7 evidence in `App/tools/BUILD-INFO.txt` (subsystem 5.2, UCRT
  forwarders bundled, no Win8+ imports; BtbN master rejected for
  importing WaitOnAddress/SetThreadDescription/ProcessPrng).
- First-run Arabic welcome + cached self-check «كله جاهز ✔», About/
  diagnostics with tool versions + open Data folder, check-only update
  notice (link only, never self-replaces), Arabic SmartScreen/hash
  guide, minimum-spec box (Win7 x64 / 2GB), SHA256SUMS in package.

## [1.2.1] — 2027-01-01 — Fast video opening

### Fixed
- **Video opening is 3–9x faster** (see `docs/PERF.md`): probe and
  thumbnail run in parallel (duration no longer waits for the frame),
  keyframe-only JPEG thumbnail at 480px, duration cached on disk so
  reopening is instant with no ffprobe process, waveform is lazy
  (only when shown) and streamed in chunks instead of holding all PCM
  in RAM, autosave debounced, folder scan bounded, Arabic progress
  label + «وقّف» cancel. Tk fallback probe is background too.

## [1.2.0] — 2027-01-01 — Modern simple UI, drag & drop, tours

### Added
- **Drag & drop everywhere**: drop video(s), a subtitle file, both
  together (auto-paired by filename, incl. `movie.ar.srt`), or a whole
  folder anywhere on the window; Arabic drag-over hint, friendly
  unsupported-file message, recent files, smart resume (video + cues +
  playhead + selected cue).
- **Faster opening**: async probe/thumbnail/waveform with progress (UI
  never freezes), peaks/thumbnail cache, virtualized cue model
  (5000 cues refresh+select ≈ 89ms in VM tests).
- **Modern simple UI**: home empty state with dashed drop zone and one
  huge «افتح فيديو», 3-step bar (١ افتح فيديو ← ٢ اسمع واكتب ←
  ٣ صدّر), exactly one primary button following the step, «أدوات أكثر»
  grouped menu, 48px cue rows (click = seek + inline edit, Enter
  applies), offline badge, light + dark themes, font-size setting,
  AR/EN toggle, keyboard shortcuts, portable settings, toasts,
  verb-labelled confirms, zero emoji dependence (Win7/Tahoma-safe).
- **Automated tours**: first-run Arabic guided tour (spotlight,
  skippable, replay from Help «جولة تعريفية»), bundled tiny offline
  sample project («جرّب بمثال»), and `tests/tour_automated.py`
  driving the real app headless with screenshots in `docs/tour/`.
- **Impress-me tools**: subtitle quality score /100 + «صلّح الكل»
  fix-all (words never change, undoable), «جهّز للنشر» publish pack
  (SRT + thumbnail + burned 480p when ffmpeg present), waveform
  drag-select range → new cue, batch folder queue, About dialog,
  scrubbed crash log + copy-report, lite-mode toggle.
- **Open-source readiness**: GPL-3.0-or-later `LICENSE`,
  `THIRD_PARTY_NOTICES.md`, Arabic-first `README.md`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, `SECURITY.md`, issue/PR templates
  (Arabic+English), CI workflow (Python 3.8, Windows+Ubuntu),
  tag-triggered release workflow, `docs/ARCHITECTURE.md`,
  `docs/ROADMAP.md`, `RELEASE-CHECKLIST.md`.

### Notes
- Real Windows 7 / 2GB device test still pending; Wine/Linux results
  are labelled as such. No API key embedded or logged.

## [1.1.0] — Direct Win7 exe (cross-assembled)

### Added
- **Direct `.exe` for Windows 7 x64**, cross-assembled from Linux
  (`exe-crossbuild/`): embeddable Python 3.8.10 + trimmed
  PyQt5 5.15.9 / Qt 5.15.2 (QtCore/Gui/Widgets) + UCRT runtime +
  a tiny native C launcher (subsystem 6.0). Unzip and double-click —
  no install, no Python, no browser. ~55MB folder, ~24MB zipped.
- Wine 9.0 smoke test passed (Arabic UI renders);
  screenshot in `docs/exe-wine-screenshot.png`. Real-Win7
  confirmation still pending.
- `build-exe.bat` (PyInstaller on Windows) and a GitHub Actions
  workflow (`.github/workflows/build-windows-exe.yml`) as alternate
  exe routes — see [EXE-ROUTES.md](EXE-ROUTES.md).
- App icon (`icons/FrameStudio.ico`).

### Notes
- No API key embedded; optional online Gemini uses only a key the
  user enters. ffmpeg/whisper remain optional user-installed tools.

## [1.0.0] — Frame Studio Native

### Added
- Native offline subtitle app (no browser anywhere): PyQt5 Arabic
  RTL UI with a lightweight Tkinter fallback.
- Simple 3-step flow: ١ افتح فيديو ← ٢ اسمع واكتب ← ٣ صدّر, advanced
  tools tucked behind «أدوات أكثر», offline badge.
- Subtitle editing for SRT/VTT/ASS/TXT: edit, add, delete, split,
  merge, shift, find/replace, undo, project autosave.
- Timeline + waveform, silence suggestions, 🎯 timing improvement
  (timings only — text untouched).
- I/O cuts, keep-selected, light 480p cut-video export, subtitle
  burn-in, and cut-aware subtitle export (via optional ffmpeg).
- 🎙️ اسمع واكتب auto-subtitles: offline whisper.cpp / Vosk when
  installed, or clearly-labelled online Gemini with the user's own
  key and consent.
- Simple-UI spec and mockups (`UI-UX-SIMPLE.md`, `ui-mockups/`),
  core unit tests (`tests/test_native.py`).
