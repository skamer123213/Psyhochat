@echo off
setlocal
cd /d "%~dp0"
title Psyhochat Studio - Environment Check
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m unittest discover -s tests -v
  if errorlevel 1 goto fail
  py -3 -m compileall -q psyhochat.py sectors tests
) else (
  python -m unittest discover -s tests -v
  if errorlevel 1 goto fail
  python -m compileall -q psyhochat.py sectors tests
)
if errorlevel 1 goto fail
echo.
echo CHECKS PASSED. This does not test a real Twitch login or AI API.
pause
exit /b 0
:fail
echo.
echo CHECKS FAILED. Read the errors above.
pause
exit /b 1
