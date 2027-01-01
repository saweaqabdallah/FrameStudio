@echo off
rem Frame Studio Native - offline, no browser. Needs Python 3.8.10 (tick tcl/tk + py launcher).
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw -3.8 main.py %* & exit /b)
where pythonw >nul 2>nul && (start "" pythonw main.py %* & exit /b)
echo Python not found. Install Python 3.8.10 from python.org (tick "tcl/tk and IDLE" + "py launcher"), then run again.
pause
