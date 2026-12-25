@echo off
REM ============================================================
REM  MangaGet build script (Windows 10)
REM  Output: portable app in dist\MangaGet\
REM  First-time setup:  pip install -r requirements.txt pyinstaller
REM ============================================================
setlocal
cd /d "%~dp0"

python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] PyInstaller not available for this Python. Run this first:
  echo         pip install -r requirements.txt pyinstaller
  pause
  exit /b 1
)

echo [1/2] Cleaning old build...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [2/2] Packaging via MangaGet.spec...
REM All packaging config lives in MangaGet.spec (single source of truth).
REM Plugins are scanned there at build time; adding a plugin needs NO change
REM to this file or to main.py.
python -m PyInstaller --noconfirm MangaGet.spec

if errorlevel 1 (
  echo.
  echo ===== BUILD FAILED =====
  pause
  exit /b 1
)

echo.
echo ===== BUILD OK =====
echo Portable app is in: dist\MangaGet\
echo Edit site configs directly at: dist\MangaGet\sites\*.yaml
pause
exit /b 0
