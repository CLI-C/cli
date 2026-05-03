@echo off
setlocal
cd /d "%~dp0.."

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

echo Starting Mock ERP static server...
echo URL: http://127.0.0.1:8877/mock_erp/index.html
echo.
echo Keep this window open while using Mock ERP.
echo Press Ctrl+C to stop.
echo.

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m http.server 8877
) else (
  python -m http.server 8877
)

echo.
echo Mock ERP server stopped.
pause

