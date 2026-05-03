@echo off
setlocal
set "PROJECT_ROOT=%~dp0.."
set "VENV_PY=%PROJECT_ROOT%\.venv\Scripts\python.exe"
set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if exist "%VENV_PY%" (
  "%VENV_PY%" %*
  exit /b %ERRORLEVEL%
)

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" %*
  exit /b %ERRORLEVEL%
)

python %*
