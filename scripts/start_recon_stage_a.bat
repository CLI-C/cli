@echo off
setlocal
cd /d "%~dp0.."

set "VENV_PY=%CD%\.venv\Scripts\python.exe"
set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

echo Starting Agent+RPA Platform (FastAPI)...
echo URL: http://127.0.0.1:8030/
echo Keep this window open.
echo.

if exist "%VENV_PY%" (
  "%VENV_PY%" -m services.api.app
) else if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.api.app
) else (
  python -m services.api.app
)

echo.
pause
