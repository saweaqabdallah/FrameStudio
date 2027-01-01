# Architecture — البنية

Frame Studio Native is a small native desktop app. No browser, no server,
no account. Flow: **١ افتح فيديو ← ٢ اسمع واكتب ← ٣ صدّر**
(1 Open video → 2 Listen & write → 3 Export).

```
main.py                  entry point: PyQt5 UI if available, else Tkinter fallback
native_studio/
  core.py                subtitle model + SRT/VTT/ASS/TXT parse/export, split/merge,
                         organize, timing shift, kept-segments for cuts (pure stdlib,
                         unit-tested in tests/test_native.py)
  app_qt.py              main Arabic RTL UI (PyQt5): table, timeline, waveform,
                         drag-and-drop, tours, autosave
  app.py                 lightweight Tkinter fallback UI (weak Arabic shaping on
                         some systems — PyQt5 is the primary Arabic UI)
  media.py               ffmpeg/ffplay integration: preview, waveform, cut/export,
                         burn-in (optional tools in tools/)
  transcribe.py          "اسمع واكتب": whisper.cpp / Vosk offline if installed,
                         optional Gemini online with user's own key + consent
  helpers.py             shared helpers (hashing, files, formatting)
tests/test_native.py     core unit tests (Arabic round-trips, timing, cuts)
tools/    (user-supplied) ffmpeg.exe, ffplay.exe, whisper-cli.exe — not in repo
models/   (user-supplied) ggml-*.bin / Vosk model — not in repo
```

## Design decisions
- **Python 3.8.10 + PyQt5 5.15.9/Qt 5.15.2**: last versions supporting Windows 7.
  Pins live in `requirements-windows.txt`; exe built with PyInstaller 5.13.2
  (`build-exe.bat`, `.github/workflows/build-windows-exe.yml`, `release.yml`).
- **Core has zero dependencies** (stdlib only) so parsing/timing logic is fast,
  testable anywhere, and survives UI changes.
- **Optional heavy tools stay outside**: ffmpeg/whisper/models are detected in
  `tools/`/`models/`; without them, subtitle editing/export still works offline
  and the app says clearly what needs them.
- **Video preview via ffplay** in its own window — deliberate trade-off for
  lightness and Win7 compatibility (no embedded browser/player stack).
- **Privacy**: no telemetry, no bundled keys; online transcription is opt-in
  per use with the user's own key (see `SECURITY.md`).

## History
The repository began 2026-12-24 as a C++/Qt experiment (CMake, `src/`,
`resources.qrc`). The native Python app supersedes it; legacy files are kept
and documented, not deleted. See README "History".
