@echo off
setlocal
cd /d "%~dp0.."

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

echo Starting Upload Analyzer...
echo URL: http://127.0.0.1:8020/
echo.
echo Keep this window open while uploading and analyzing invoice files.
echo Press Ctrl+C to stop.
echo.

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.api.upload_server
) else (
  python -m services.api.upload_server
)

echo.
echo Upload Analyzer stopped.
pause

