@echo off
rem Build a real Windows exe ON WINDOWS (PyInstaller cannot cross-build from Linux).
rem Needs Python 3.8.10 (Win7) + internet once for pip. Produces a folder exe.
cd /d "%~dp0"
py -3.8 -m pip install --upgrade -r requirements-windows.txt "pyinstaller==5.13.2" || goto :fail
py -3.8 -m PyInstaller --noconfirm --windowed --name FrameStudioNative ^
  --exclude-module PyQt5.QtWebEngineWidgets --exclude-module PyQt5.QtWebEngineCore ^
  --exclude-module PyQt5.QtQml --exclude-module PyQt5.QtQuick ^
  --add-data "README.md;." main.py || goto :fail
echo.
echo Done: dist\FrameStudioNative\FrameStudioNative.exe
echo Copy tools\ (ffmpeg.exe, ffplay.exe, whisper-cli.exe) and models\ next to the exe if you use them.
pause
exit /b 0
:fail
echo Build failed - see messages above.
pause
exit /b 1
