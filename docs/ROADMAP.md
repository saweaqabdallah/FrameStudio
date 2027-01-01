# Roadmap — خطة الطريق

Guiding rule: **lightweight, offline, Arabic-first, Windows 7 + 2GB RAM.**
Anything that breaks that rule needs a very good reason.

## Now (v1.x)
- [ ] First GitHub release: one-click exe zip (tag → `release.yml`)
- [ ] Real Windows 7 / 2GB device test + fixes from it
- [ ] Screenshots/tour in README (drag-drop: open → listen → export)
- [ ] Repo polish: description, topics, issue templates live

## Next
- [ ] Legacy C++/Qt files moved under `legacy/cpp-qt/` (cleanup PR)
- [ ] Model download helper with size/RAM table (whisper tiny/base, Vosk Arabic)
- [ ] More subtitle polish: reading-speed warnings, Arabic punctuation helpers
- [ ] Keyboard-first editing shortcuts + cheat-sheet in docs
- [ ] Changelog habit per release (Arabic + English notes)

## Later / ideas (not promised)
- [ ] Bundled tiny offline model option for first-run transcription
- [ ] Karaoke/word-timing export where the engine supports it
- [ ] Translation assist (offline dictionary first, online only opt-in)
- [ ] Docs site (GitHub Pages) if the audience grows

## Explicitly not planned
- Browser/Electron rewrite, accounts, cloud sync, telemetry, ads,
  dropping Windows 7 / raising RAM floor, bundled API keys.
