@echo off
setlocal
cd /d "%~dp0"
title Psyhochat Studio - Build EXE

echo ==============================================
echo   Psyhochat Studio - Windows EXE builder
echo ==============================================

where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo ERROR: Python 3 is not installed or not on PATH.
    echo Install Python 3.11 or 3.12 and enable Add Python to PATH.
    pause
    exit /b 1
  ) else (
    set "PY=python"
  )
)

%PY% -m pip install --upgrade pip
if errorlevel 1 goto fail
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "Psyhochat Studio" --icon "psyhochat.ico" --add-data "psyhochat.ico;." --add-data "logo;logo" --add-data "end_approach.png;." --hidden-import "sectors.ai_engine" --hidden-import "sectors.config_store" --hidden-import "sectors.ai_client" --hidden-import "sectors.diagnostics" --hidden-import "gym_bot" --hidden-import "updater" --collect-all "cv2" --collect-all "numpy" --collect-all "mss" --collect-all "keyboard" --version-file "version_info.txt" psyhochat.py
if errorlevel 1 goto fail

echo.
echo BUILD COMPLETE: dist\Psyhochat Studio.exe
echo Copy the EXE to a writable folder. Keep messages/settings/log files next to it as needed.
pause
exit /b 0
:fail
echo.
echo BUILD FAILED. Read the error above and save it for troubleshooting.
pause
exit /b 1
