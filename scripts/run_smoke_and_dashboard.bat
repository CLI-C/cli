@echo off
setlocal
cd /d "%~dp0.."

set "BUNDLED_PY=C:\Users\cli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "DATASET=data\synthetic\batch_20260429_133631"
set "INBOX=data\inbox\batch_20260429_133631_inbox"

echo Running smoke demo...
echo Dataset: %DATASET%
echo Inbox:   %INBOX%
echo.

if exist "%BUNDLED_PY%" (
  "%BUNDLED_PY%" -m services.pipeline.smoke_run --dataset-dir "%DATASET%" --inbox-dir "%INBOX%" --top-n 5
  "%BUNDLED_PY%" -m dashboards.build_dashboard
) else (
  python -m services.pipeline.smoke_run --dataset-dir "%DATASET%" --inbox-dir "%INBOX%" --top-n 5
  python -m dashboards.build_dashboard
)

echo.
echo Dashboard:
echo F:\RPA\dashboards\ap_dashboard.html
echo.
pause

