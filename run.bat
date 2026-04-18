@echo off
:: Weight Tracker – Task Scheduler launcher
:: Place this file next to tracker.py and point Task Scheduler at it.

set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

:: Activate virtual environment if present
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
)

python tracker.py >> logs\tracker.log 2>&1
