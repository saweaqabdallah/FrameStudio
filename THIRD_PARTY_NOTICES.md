# Third-party notices / تراخيص الطرف الثالث

Frame Studio Native's own code is licensed **GPL-3.0-or-later**
(see [LICENSE](LICENSE)). This file explains why, and lists every
third-party component the app uses, bundles, or can optionally call —
what license it carries, whether it ships in the exe zip, and what a
distributor must do. It is a good-faith summary, **not legal advice**.

## Why GPL-3.0-or-later (the short version)

The deciding component is **PyQt5**. PyQt5 is dual-licensed by
Riverbank Computing under the **GPL v3** or a paid commercial license —
unlike Qt itself, it is **not available under the LGPL**. Riverbank's
own documentation states: *"If you use the GPL version then your own
code must also use a compatible license"* and *"PyQt5, unlike Qt, is
not available under the LGPL."*

The exe zip bundles PyQt5 binaries, so distributing it under a
permissive license (MIT/BSD/Apache) or as closed source would not be
compatible with PyQt5's GPL terms without buying Riverbank's
commercial license. Licensing the app itself **GPL-3.0-or-later** is
the defensible, no-cost route: it is compatible with PyQt5 (GPL-3.0),
Qt (LGPL-3.0), Python (PSF), and every optional tool below, and it
keeps the app free for the people it is built for. Anyone who wants
to ship a proprietary derivative can instead buy the commercial
PyQt (and, if needed, Qt) licenses from their owners.

Sources checked 2027-01-01:

- PyQt5 license: <https://www.riverbankcomputing.com/static/Docs/PyQt5/introduction.html>
- Riverbank license FAQ: <https://www.riverbankcomputing.com/commercial/license-faq>
- Qt LGPL obligations: <https://www.qt.io/development/open-source-lgpl-obligations>
- FFmpeg license: <https://ffmpeg.org/doxygen/9.1/md_LICENSE.html>

## Components bundled in the exe zip

| Component | Version used | License | Notes / obligations |
|---|---|---|---|
| **Frame Studio Native** (this app) | — | GPL-3.0-or-later | Source must accompany binary distributions (or a valid GPL source offer). |
| **PyQt5** (Riverbank Computing) | 5.15.9 | **GPL-3.0** (or commercial) | The reason the app is GPL. Trimmed to QtCore/Gui/Widgets bindings + sip. Corresponding source: the PyQt5 5.15.9 sdist from PyPI/Riverbank. |
| **PyQt5-sip** | 12.12.2 | GPL-3.0 (same dual terms) | Ships as `sip.pyd` inside the PyQt5 package. |
| **Qt** (The Qt Company) | 5.15.2 | **LGPL-3.0** for the modules used (QtCore, QtGui, QtWidgets, QtSvg + platform/style/image plugins) | Dynamically linked DLLs, replaceable by the user — keep it that way (no static linking). Distributors must include the LGPL-3.0 + GPL-3.0 texts, a prominent notice that Qt is used under LGPL, and provide (or offer) the complete corresponding Qt 5.15.2 source under their own control; a link to qt.io alone is not sufficient per Qt's guidance. Some Qt add-on modules are GPL-only — do not add new Qt modules without checking their license first. |
| **Python / CPython** (embeddable) | 3.8.10 | PSF License Agreement v2 | Permissive; retain the PSF copyright notice and license text (the embeddable zip's `LICENSE.txt` ships in the folder — do not strip it). No source disclosure required for the app. |
| **Microsoft UCRT / VC++ runtime DLLs** | VS2015-era redistributables | Microsoft redistributable terms | `ucrtbase.dll`, `api-ms-win-*` forwarders, `msvcp140*`, `vcruntime140*` are included so the app runs on Windows 7 without updates. They are redistributed unmodified as Microsoft permits for application deployment; they are not open source and not covered by this project's GPL. |
| **App icon & screenshots** (`icons/`, `docs/`, `ui-mockups/`) | — | GPL-3.0-or-later (same as the app) | Original assets created for this project; no third-party icon/font packs are bundled. UI fonts are the user's system fonts (Tahoma / Segoe UI), not redistributed. |

> **Release packaging note:** the exe zip should ship with `LICENSE`
> (GPL-3.0), this file, and the Qt LGPL-3.0 text, plus a pointer to
> where the exact corresponding source for this build (app + PyQt5 +
> Qt) can be obtained. See [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md).

## Optional tools — NOT bundled, user-installed

These are never included in the repo or the exe zip (`.gitignore`
blocks them). The app only launches them as separate processes if the
user puts them in `tools\` / `models\`. Their licenses therefore do
not change the app's license, but anyone who *redistributes* them
(e.g. a "full pack" zip) takes on their obligations.

| Tool | License | Notes |
|---|---|---|
| **FFmpeg / ffplay / ffprobe** | LGPL-2.1-or-later by default; **GPL-2.0-or-later / GPL-3.0-or-later** if built with `--enable-gpl` (and `--enable-version3`), which most Windows static builds (gyan.dev, BtbN) are, because they include libx264 etc. `--enable-nonfree` builds must not be redistributed at all. | Check the actual build with `ffmpeg -L` and `ffmpeg -buildconf`. If you redistribute a GPL build, include its license text and corresponding source offer. Codec patents (H.264/AAC…) are separate from copyright licenses. |
| **whisper.cpp** (`whisper-cli.exe`) | MIT (© The ggml authors) | Keep the copyright/permission notice if redistributed. |
| **Whisper models** (`ggml-*.bin`) | MIT (© OpenAI) for the original weights; ggml conversions carry the same MIT terms | Check the license file/model card of the exact file you download — third-party fine-tunes and conversions can differ. |
| **Vosk API** (`pip install vosk`, source installs only) | Apache-2.0 (© Alpha Cephei Inc.; includes Kaldi/OpenFST, also Apache-2.0) | Include the Apache-2.0 text and any NOTICE file if redistributed. |
| **Vosk models** (`models\vosk*`) | Mostly Apache-2.0 — **but not all**: a few models are AGPL, LGPL-3.0, MIT, or CC-BY-NC-SA | Check the license column for the exact model on the Vosk models list before redistributing; the Arabic small model used here is Apache-2.0. |
| **Google Gemini API** (optional online mode) | Google's API terms; bring-your-own-key | No Google code or key is bundled. Audio is sent to Google only when the user picks this mode and consents; usage is governed by Google's terms and the user's own API key/quota. |
| **PyInstaller** (only for `build-exe.bat` / CI builds) | GPL-2.0-or-later with a bootloader exception that permits distributing the produced exe under the app's own license | Build-time tool only; not part of the shipped app's code. |

## What this means in practice

- **Using** the app: no obligations. Use it for anything, including
  paid work; your subtitles and videos are yours.
- **Sharing the exe zip**: share it whole, keep `LICENSE` and this
  file inside, and point recipients to the source of the exact build.
- **Modifying / forking**: welcome — keep it GPL-3.0-or-later (or buy
  commercial PyQt/Qt licenses), keep the notices, and mark your changes.
- **Selling copies**: allowed under the GPL, as long as recipients get
  the same freedoms and source access. You cannot add restrictions
  (no DRM/anti-relinking terms) on top.
