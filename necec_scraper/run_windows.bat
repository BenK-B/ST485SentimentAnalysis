@echo off
REM One-click setup + run (Windows). Double-click, or run:  run_windows.bat --quick
cd /d "%~dp0"
if not exist .venv (
  echo First run: setting up ^(1-2 minutes^)...
  python -m venv .venv
  .venv\Scripts\python -m pip install -q --upgrade pip
  .venv\Scripts\pip install -q -r requirements.txt
)
.venv\Scripts\python necec_scraper.py %*
pause
