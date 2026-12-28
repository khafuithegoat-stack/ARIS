@echo off
title ARIS: testing the strong models
cd /d "%~dp0"
python test_strong.py
if errorlevel 1 pause
