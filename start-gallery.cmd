@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m photolab.gallery %*
) else (
  py -m photolab.gallery %*
)
if errorlevel 1 pause
