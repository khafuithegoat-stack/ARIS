@echo off
set "PY=C:\Python315\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0copilot_key.py" --off
pause
