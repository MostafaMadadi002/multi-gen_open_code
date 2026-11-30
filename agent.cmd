@echo off
REM Agent CLI from any folder. ROOT is the multi gen repo (not this .cmd's directory when copied to PATH).
set "ROOT=C:\Users\Mostafa_Madadi\Desktop\multi gen"
set "PYTHONPATH=%ROOT%"
if exist "%ROOT%\.venv-agent\Scripts\python.exe" (
  "%ROOT%\.venv-agent\Scripts\python.exe" -m agent %*
  exit /b %ERRORLEVEL%
)
python -m agent %*
exit /b %ERRORLEVEL%
