@echo off
rem Start the SmartCampus web app, then open http://localhost:8000
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
start "" http://localhost:8000
"..\.venv\Scripts\python.exe" web\server.py 8000
pause
