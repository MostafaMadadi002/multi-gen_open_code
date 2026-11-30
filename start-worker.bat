@echo off
chcp 65001 >nul
title Agent Worker
cd /d "%~dp0"

echo.
echo === Starting agent worker (proxy + MCP + OpenCode) ===
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-agent.ps1"
set ERR=%ERRORLEVEL%

echo.
if %ERR% neq 0 (
  echo [FAIL] exit code %ERR%
) else (
  echo Done.
  echo.
  echo UI shell (Chat + IDLE + history):
  echo   double-click  start-shell.bat
  echo   then open     http://127.0.0.1:8788/
)
echo.
pause
