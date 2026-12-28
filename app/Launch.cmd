@echo off
cd /d "%~dp0"
set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
if exist "%PYTHON%" (
  start "" "%PYTHON%" "%~dp0app.py"
  exit /b
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
  start "" pythonw.exe "%~dp0app.py"
  exit /b
)
echo Python 3.10 or newer with Tk is required. https://www.python.org/downloads/windows/
pause
