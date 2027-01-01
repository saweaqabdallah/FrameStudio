# Audit — Professional Distribution Milestone (from v1.4.5)

Date: 2027-01-01 · Auditor: Muse for halwa · Scope: distribution only, no architecture change.

## Verified baseline
- Native Python 3.8.10 + PyQt5 5.15.9/Qt 5.15.2, Arabic-first, offline-first, GPL-3.0-or-later.
- Unit tests: **44 OK** (2027-01-01, Linux Python 3.12; CI pins 3.8 on Windows 2022 + Ubuntu).
- v1.4.5 custom Setup (64,012,366 B): Arabic RTL wizard, per-user install to
  `%LOCALAPPDATA%\FrameStudio`, no admin, desktop + Start-menu shortcuts,
  launch-after-install, HKCU uninstall entry, `Uninstall.exe`, Data preserved.
- Wine-verified: wizard, silent install, shortcuts, launch-after-install (ready-file),
  second launch, uninstall preserving `Data/`. Wine is **not** a Windows 7 claim.
- Bundled offline: ffmpeg/ffplay, whisper-cli, libvosk. No ASR models, no Gemini key.
- Slimming 119 MB → 64 MB via solid Zstd payload + symbol stripping (v1.4.4/1.4.5).

## Gaps found → addressed this milestone
1. No professional naming/downloads trio → `FrameStudio-Setup-x64.exe`,
   `FrameStudio-Portable-x64.zip`, `FrameStudio-Source.zip` + `SHA256SUMS.txt`.
2. No installer source in repo → `installer/FrameStudio.iss` (Inno) + custom-setup
   justification in `docs/INSTALLATION.md`; shipped setup stays the custom one
   (Arabic RTL, Zstd-solid, no-admin) until Inno is built/tested on Windows.
3. Docs scattered → `docs/INSTALLATION.md`, `docs/TROUBLESHOOTING.md`,
   `docs/BUILDING.md`, SECURITY.md network inventory.
4. Release workflow built only a PyInstaller zip → extended to tests → portable →
   source → checksums → draft release notes; publishing stays manual/approved.
5. No issue templates → `.github/ISSUE_TEMPLATE/` (bug AR/EN, feature).

## Known limitations / honest status
- **Real Windows 7 SP1 x64 / 2 GB / Tahoma: NOT yet verified.** Gate: Grandpa's PC.
  Do not claim Win7 compatibility as proven until that test passes.
- Unsigned exe: SmartScreen warning expected; SHA-256 published; signing later.
- ASR offline quality is draft (Vosk/Whisper small models); Gemini needs user's key + consent.
- GitHub workflow files may need halwa to add via web UI (App lacks workflows permission).
- No auto-update yet (manual upgrade preserves Data; update check is notify-only).
