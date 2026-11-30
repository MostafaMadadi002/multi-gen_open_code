@echo off
chcp 65001 >nul
title Agent Shell UI
cd /d "%~dp0"

echo.
echo === Agent Shell (Chat + IDLE) ===
echo.

REM Ensure core stack is up
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-agent.ps1"
if errorlevel 1 (
  echo [FAIL] start-agent.ps1
  pause
  exit /b 1
)

set PYTHONPATH=%~dp0
set PY=%~dp0.venv-agent\Scripts\python.exe
if not exist "%PY%" set PY=python

echo [..] starting shell API :8878 ...
start "agent-shell-api" /MIN cmd /c "set PYTHONPATH=%~dp0&& set PYTHONPATH=%~dp0&& "%PY%" -m agent.shell_server"

timeout /t 3 /nobreak >nul
powershell -NoProfile -Command "try { Invoke-WebRequest http://127.0.0.1:8878/api/health -UseBasicParsing -TimeoutSec 5 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo [FAIL] shell API did not start on :8878 — see %%USERPROFILE%%\agent-data\logs\shell.err.log
  pause
  exit /b 1
)

REM Prefer built UI on :8878; else vite dev on :5173
if exist "%~dp0web\dist\index.html" (
  echo Opening http://127.0.0.1:8878/
  start "" "http://127.0.0.1:8878/"
) else (
  echo [..] web\dist missing — starting Vite dev :5173
  pushd "%~dp0web"
  if not exist node_modules (
    echo [..] npm install ...
    call npm install
  )
  start "agent-shell-vite" cmd /c "npm run dev"
  popd
  timeout /t 3 /nobreak >nul
  start "" "http://127.0.0.1:5173/"
)

echo.
echo ========================================
echo   AGENT SHELL  (Chat + IDLE + history)
echo   http://127.0.0.1:8878/
echo ========================================
echo   NOT OpenCode empty page (:4096)
echo   That one is only for raw sessions.
echo.
pause
