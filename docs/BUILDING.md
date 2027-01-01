# Building — البناء من المصدر

Pins (Win7-safe): Python 3.8.10 x64, PyQt5 5.15.9 / Qt 5.15.2, PyInstaller 5.13.2.
```bat
py -3.8 -m pip install -r requirements-windows.txt pyinstaller==5.13.2
py -3.8 -m unittest discover -s tests -v
build-exe.bat
```
Installer: custom setup source lives with the release build (`exe-build/setup/`);
Inno alternative: open `installer/FrameStudio.iss` in Inno Setup 6 on Windows,
point `PayloadDir` at the built app folder, compile. Portable: zip the slim
standalone exe + README (see RELEASE-CHECKLIST.md). Never bundle API keys or
ASR models in the main packages; publish SHA-256 for every asset.
