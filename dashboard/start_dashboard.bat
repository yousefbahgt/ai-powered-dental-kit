@echo off
setlocal
cd /d "%~dp0"
title Dental Kit Dashboard

if not exist ".venv\Scripts\activate.bat" (
    echo Creating the virtual environment, first run only...
    py -m venv .venv || python -m venv .venv
    call ".venv\Scripts\activate.bat"
    pip install -r requirements.txt
) else (
    call ".venv\Scripts\activate.bat"
)

echo Starting Dental Kit Dashboard on http://127.0.0.1:5000
echo Keep this window open while you use the dashboard.
start "" "http://127.0.0.1:5000"
python app.py
pause
