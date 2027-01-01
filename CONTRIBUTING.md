# Contributing / المساهمة

شكرًا لاهتمامك! Frame Studio Native برنامج ترجمة عربي بسيط للأجهزة
القديمة. أي مساهمة مرحّب بيها طول ما هي بتحافظ على روحه:
**بسيط، عربي أولًا، خفيف، ويشتغل على Windows 7 بـ2GB رام.**

Thanks for contributing! The one rule above all: keep it simple,
Arabic-first, lightweight, and Win7-safe.

## Dev setup / إعداد بيئة التطوير

- **Python 3.8.10** is the target (last Python supporting Windows 7).
  Code must run on 3.8 — no `match`, no `X | Y` type unions at runtime,
  no stdlib modules added after 3.8. Developing on a newer Python is
  fine as long as 3.8 compatibility is kept.
- Install the UI dependency (pinned, Win7-safe Qt 5.15):
  - Windows: `py -3.8 -m pip install -r requirements-windows.txt`
  - Linux/macOS: `python3 -m pip install "PyQt5==5.15.9"` (or your
    distro's `python3-pyqt5`). Without PyQt5 the app falls back to the
    Tkinter UI — that fallback must keep working.
- Run: `python main.py [video]` (or `FrameStudioNative.bat` on Windows).
- Optional tools for media/transcription features go in `tools\` and
  `models\` (ffmpeg/ffplay, whisper-cli + `ggml-*.bin`, Vosk model) —
  see the README. They are gitignored; **never commit binaries, models,
  or API keys.**

## Tests / الاختبارات

```bash
python -m unittest discover -s tests -v
```

- Core logic (`native_studio/core.py`) must stay pure-stdlib and
  unit-tested; add a test with every core change.
- UI changes: say how you tested them (which OS, PyQt5 or Tk, window
  size). A screenshot at 1024×600 is gold.
- Never claim Windows 7 results you didn't observe — Wine/Linux results
  are labelled as such (see EXE-ROUTES.md).

## UI principles / مبادئ الواجهة

Full spec: [UI-UX-SIMPLE.md](UI-UX-SIMPLE.md). The essentials:

1. **Three steps only** on the surface: ١ افتح فيديو ← ٢ اسمع واكتب ←
   ٣ صدّر. One big primary button = the next step. Everything else
   lives behind «أدوات أكثر».
2. **Arabic first, plain words.** Egyptian-dialect labels, large type
   (content ≥15px), tap targets ≥48px, RTL layout (step ١ on the
   right). Timestamps/file names stay LTR. Timelines/seek bars are
   always LTR (left = start).
3. **Honest states.** Offline badge always visible; anything online is
   labelled «أونلاين» on the button itself and asks consent. Errors
   are one plain Arabic sentence + one fix, never a log dump.
4. **Lightweight.** Flat colors, no blur/glass/animation, no browser
   engine, no heavy dependencies. Must stay usable at 1024×600 on
   2GB RAM. Don't rely on colour emoji (Win7/Tahoma shows boxes) —
   every icon gets a word next to it.
5. **Safe by default.** Undo always visible; autosave; nothing
   destructive without a clear, verb-labelled confirmation; the app
   never deletes user files.

## Code guidelines

- Match the existing style: small modules (`core` = logic,
  `media` = ffmpeg, `transcribe` = engines, `app_qt` / `app` = UIs),
  UTF-8 Arabic strings, comments that explain *why*.
- Optional tools must degrade honestly: if ffmpeg/whisper/Vosk is
  missing, say so in plain Arabic and keep editing working.
- No network calls except the clearly-labelled, consent-gated Gemini
  mode with the user's own key. Keys are never logged, echoed, or
  committed.
- New dependencies need a strong reason and a Win7-compatible version;
  check their license against [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
  (the app is GPL-3.0-or-later because PyQt5 is GPL-3.0).

## Pull request checklist

- [ ] Runs on Python 3.8; `python -m unittest discover -s tests` passes
- [ ] Tested the UI path I changed (say where: Win7 / Windows / Wine / Linux, PyQt5 / Tk)
- [ ] Arabic labels plain and correct; layout checked RTL at 1024×600
- [ ] No binaries, models, keys, personal paths, or generated files committed
- [ ] `CHANGELOG.md` updated under **Unreleased**
- [ ] Docs updated if behaviour/options/shortcuts changed

By contributing you agree your contribution is licensed
GPL-3.0-or-later, same as the project.
