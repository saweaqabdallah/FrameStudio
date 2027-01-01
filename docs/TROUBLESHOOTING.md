# Troubleshooting — حل المشاكل

- **SmartScreen blocks Setup:** More info → Run anyway, after checking SHA-256.
- **Installed but app didn't open:** read `Data\logs\launch.log` beside the install
  (or `%LOCALAPPDATA%\FrameStudio\Data\logs\launch.log`); send that file, never your key.
- **«نزّل ffplay» / missing tool:** use Setup/Portable builds (tools bundled);
  source runs need ffmpeg/ffplay in `tools/` — see BUILDING.md.
- **No speech recognition:** Gemini needs your own key + consent; offline needs a
  Whisper/Vosk model download inside the app (sizes shown before download).
- **Arabic boxes/emoji:** old Win7 fonts; UI text is Tahoma-safe, emoji may box.
- **Slow first open:** first run extracts ~300 MB; later launches use cache.
- **Read-only folder:** portable falls back to `%LOCALAPPDATA%\FrameStudio`.
- **Upgrade lost settings?** Data is preserved by design; check `Data\` in the
  install folder before reinstalling elsewhere.
