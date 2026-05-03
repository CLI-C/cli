@echo off
setlocal
cd /d "%~dp0.."

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

echo Starting Ecommerce Recon Stage A...
echo URL: http://127.0.0.1:8030/
echo Keep this window open.
echo.

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.api.recon_server
) else (
  python -m services.api.recon_server
)

echo.
pause

