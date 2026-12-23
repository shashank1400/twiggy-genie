@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.12 is required. Install Python and add it to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed.
  pause
  exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
echo Starting Twiggy Genie at http://127.0.0.1:8000
echo Use Ctrl+C to stop. Without a Gemini key the local demo planner is used.
".venv\Scripts\python.exe" -m uvicorn backend.main:app --env-file .env --port 8000
pause
