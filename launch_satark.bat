@echo off
title SATARK - 60s Chaos Engine
cd /d "%~dp0"
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:8000"
py -3.14 server.py
pause
