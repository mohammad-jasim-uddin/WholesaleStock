@echo off
setlocal
cd /d "%~dp0"
title WholesaleStock Pro - Shared WiFi
py -3.11 --version >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.11 64-bit from python.org first.
  pause
  exit /b 1
)
echo Use one existing computer as the host. Keep this window open.
echo Trusted private network only; do not use on public or guest WiFi.
ipconfig
py -3.11 app.py --lan
echo.
echo Server stopped. Any errors are shown above.
pause
