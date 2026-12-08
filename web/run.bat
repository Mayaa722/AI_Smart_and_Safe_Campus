@echo off
rem Start the SmartCampus web app, then open http://localhost:8000
rem Uses .venv inside the repo (README setup), else a .venv next to the repo folder, else python on PATH.
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
set PY=python
if exist "..\.venv\Scripts\python.exe" set PY=..\.venv\Scripts\python.exe
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
start "" http://localhost:8000
"%PY%" web\server.py 8000
pause
