@echo off
setlocal
cd /d "%~dp0"
title WholesaleStock Pro - Local
py -3.11 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 not found. Install Python 3.11 64-bit from python.org.
  echo No packages, VS Code or PyCharm are needed.
  pause
  exit /b 1
)
py -3.11 app.py
echo.
echo WholesaleStock Pro stopped. Any errors are shown above.
pause
