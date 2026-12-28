@echo off
title Trying ARIS for real
cd /d "%~dp0"
python benchmark.py front
python benchmark.py live
pause
