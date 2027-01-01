# Installation — التثبيت

## Downloads / التنزيلات
| File | Use |
|---|---|
| `FrameStudio-Setup-x64.exe` | **Recommended.** Normal Windows installation. |
| `FrameStudio-Portable-x64.zip` | No installation; unzip anywhere and run. |
| `FrameStudio-Source.zip` | Developers/contributors. |
Verify `SHA256SUMS.txt` before running (PowerShell: `Get-FileHash .\FrameStudio-Setup-x64.exe`).

## Setup (Windows 7 SP1 x64 and newer; per-user, no admin)
1. Double-click `FrameStudio-Setup-x64.exe`. SmartScreen may warn (unsigned):
   **More info → Run anyway** — only if the SHA-256 matches.
2. Arabic wizard: welcome → license (GPL-3.0-or-later) → folder
   (default `%LOCALAPPDATA%\FrameStudio`) → desktop/Start-menu shortcuts → install.
3. Tick **launch after install**. Find it later in Start Menu → Frame Studio.
4. Upgrade: run the newer Setup over the old one. Projects/settings in `Data\`
   are preserved. Uninstall: Settings/Control Panel or `Uninstall.exe`;
   `Data\` is kept so reinstalling restores your work. Delete `Data\` manually
   only if you truly want everything gone.

## Portable / المحمولة
Unzip `FrameStudio-Portable-x64.zip`, double-click `FrameStudio.exe`.
First run prepares its cache beside the exe; settings/projects stay in `Data\`
beside it. Read-only location → falls back to `%LOCALAPPDATA%\FrameStudio`
with an Arabic notice. Delete the folder = clean removal.

## Installer technology decision
Shipped setup is our custom C installer: Arabic RTL wizard, solid-Zstd payload
(64 MB vs 119 MB), per-user/no-admin, ready-file launch verification, Arabic
error dialog with log path. `installer/FrameStudio.iss` provides an equivalent
Inno Setup 6 configuration (Win7 SP1+ compatible, per-user) for maintainers who
build on Windows; switch only after Inno build passes the same Wine/Win7 QA.
