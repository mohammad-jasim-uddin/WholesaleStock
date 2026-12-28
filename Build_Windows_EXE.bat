@echo off
setlocal
cd /d "%~dp0"
title Build optional WholesaleStock Pro EXE
py -3.11 --version || goto failed
py -3.11 -m venv .exe-build-311 || goto failed
".exe-build-311\Scripts\python.exe" -m pip install --only-binary=:all: --upgrade pip || goto failed
".exe-build-311\Scripts\python.exe" -m pip install --only-binary=:all: "pyinstaller>=6,<7" || goto failed
".exe-build-311\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --name WholesaleStockPro --add-data "static;static" --add-data "data;data" app.py || goto failed
echo Build completed. Run dist\WholesaleStockPro\WholesaleStockPro.exe
echo Copy the whole dist\WholesaleStockPro folder if moving the app.
pause
exit /b 0
:failed
echo Build failed. You can still use Start_Wholesale.bat with Python 3.11.
pause
exit /b 1
