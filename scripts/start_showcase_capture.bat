@echo off
setlocal
cd /d "%~dp0.."

echo ==========================================
echo  RPA+AI Showcase Capture Starter
echo ==========================================
echo.
echo 1) Starting Recon server: http://127.0.0.1:8030/
echo 2) Open browser and follow docs/assets/README.md
echo 3) Sample CSVs are under data/recon_samples/
echo.

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m services.api.recon_server
) else if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.api.recon_server
) else (
  python -m services.api.recon_server
)
