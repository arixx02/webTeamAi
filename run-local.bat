@echo off
setlocal
title Agent Team - Local launcher

set "ROOT=%~dp0"

echo.
echo === Agent Team - local launcher ===
echo Project root: %ROOT%
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found in PATH. Install Python 3.11+ and retry.
  pause
  exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
  echo [ERROR] npm not found in PATH. Install Node.js 20+ and retry.
  pause
  exit /b 1
)

REM ---- backend setup (only the first time) ---------------------------------
if not exist "%ROOT%backend\.venv\Scripts\python.exe" (
  echo [setup] Creating backend virtual environment...
  python -m venv "%ROOT%backend\.venv"
  if errorlevel 1 goto :failed
)

if not exist "%ROOT%backend\.venv\Scripts\uvicorn.exe" (
  echo [setup] Installing backend dependencies...
  "%ROOT%backend\.venv\Scripts\python" -m pip install -r "%ROOT%backend\requirements.txt"
  if errorlevel 1 goto :failed
)

if not exist "%ROOT%backend\.env" (
  echo [warn] backend\.env not found. Copy backend\.env.example to backend\.env
  echo [warn] and add your provider keys, otherwise LLM calls will fail visibly.
)

REM ---- frontend setup (only the first time) --------------------------------
if not exist "%ROOT%frontend\node_modules" (
  echo [setup] Installing frontend dependencies...
  pushd "%ROOT%frontend"
  call npm install
  popd
  if errorlevel 1 goto :failed
)

REM ---- launch ---------------------------------------------------------------
echo.
echo [start] Backend  --^> http://127.0.0.1:8000  (API + WebSocket)
echo [start] Frontend --^> http://localhost:3000  (web UI)
echo [start] Opening two windows; close them to stop the servers.
echo.

start "AgentTeam Backend" /D "%ROOT%backend" cmd /k "set PYTHONIOENCODING=utf-8&& .venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "AgentTeam Frontend" /D "%ROOT%frontend" cmd /k "npm run dev"

ping -n 9 127.0.0.1 >nul
explorer.exe http://localhost:3000

echo Done. The launcher window can be closed.
ping -n 4 127.0.0.1 >nul
exit /b 0

:failed
echo.
echo [ERROR] Setup failed. Check the messages above and run this file again.
pause
exit /b 1
