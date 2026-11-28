@echo off
cd /d "%~dp0"
title EGG-CALIBRATE chrome
python -m macro.calibrate --profile chrome
pause
