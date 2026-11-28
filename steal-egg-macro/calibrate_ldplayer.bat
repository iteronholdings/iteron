@echo off
cd /d "%~dp0"
title EGG-CALIBRATE ldplayer
python -m macro.calibrate --profile ldplayer
pause
