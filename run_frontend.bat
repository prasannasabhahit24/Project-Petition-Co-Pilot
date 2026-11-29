@echo off
setlocal
cd /d "%~dp0frontend"
if not exist "node_modules" (
  echo First run: installing frontend packages...
  call npm install || goto :fail
)
echo Starting Petition Co-Pilot frontend on http://localhost:5173 (open it in Chrome or Edge) ...
call npm run dev
pause
exit /b

:fail
echo Could not install the frontend packages. Install Node.js 18+ and try again.
pause
exit /b 1
