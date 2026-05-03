@echo off
setlocal
cd /d "%~dp0.."

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

echo Starting RPA Agent API...
echo URL: http://127.0.0.1:8010/
echo.
echo Keep this window open while using the browser or Yingdao.
echo Press Ctrl+C to stop.
echo.

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.api.local_server
) else (
  python -m services.api.local_server
)

echo.
echo API server stopped.
pause

