@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m pip install -r requirements.txt && py -3 psyhochat.py) || (python -m pip install -r requirements.txt && python psyhochat.py)
if errorlevel 1 pause
