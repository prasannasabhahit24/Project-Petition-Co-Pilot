@echo off
setlocal
cd /d "%~dp0backend"
rem No API key is needed. Without OPENAI_API_KEY the app runs in local mode and never calls OpenAI.

if exist "venv\Scripts\python.exe" goto :run
echo First run: creating backend\venv and installing the requirements...
python -m venv venv || goto :fail
"venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
echo Installing the optional spoken-language detection (local, no key; ~140 MB model on first use)...
"venv\Scripts\python.exe" -m pip install -r requirements-voice.txt || echo Voice language detection not installed: the app works without it.

:run
if defined OPENAI_API_KEY (
  echo OPENAI_API_KEY is set: optional live AI mode. Run "set USE_OPENAI=0" first to stay local.
) else (
  echo No OPENAI_API_KEY: local mode. No API key, credits or internet AI service needed.
)
echo Starting Petition Co-Pilot backend on http://localhost:8000 ...
"venv\Scripts\python.exe" -m uvicorn app.main:app --reload --port 8000
pause
exit /b

:fail
echo Could not set up the backend. Install Python 3.12+ and try again.
pause
exit /b 1
