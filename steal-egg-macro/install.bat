@echo off
cd /d "%~dp0"
python --version || (echo Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
python -m pip install -r requirements.txt
pause
