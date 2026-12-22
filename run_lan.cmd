@echo off
cd /d %~dp0

if exist "..\.venv\Scripts\python.exe" (
  set "PY=..\.venv\Scripts\python.exe"
) else if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)

echo Starting web app on LAN (0.0.0.0:8000)...
echo Share URL: http://10.167.215.48:8000/
echo.
%PY% -m uvicorn app.main:app --host 0.0.0.0 --port 8000
