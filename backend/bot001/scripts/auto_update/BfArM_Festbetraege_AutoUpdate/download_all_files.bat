@echo off
chcp 65001 >nul
REM BfArM Festbetraege - Download All Historical Files

echo ========================================
echo BfArM Festbetraege Historical Files Download
echo Downloading all files from 2024-2026
echo ========================================
echo.

REM Switch to script directory
cd /d "%~dp0"

REM Check Python installation
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.7+
    pause
    exit /b 1
)

echo [1/3] Installing Python dependencies...
pip install requests beautifulsoup4 -q

echo.
echo [2/3] Checking LetsVPN connection...
tasklist /FI "IMAGENAME eq LetsVPN.exe" 2>NUL | find /I /N "LetsVPN.exe">NUL
if errorlevel 1 (
    echo.
    echo [WARNING] LetsVPN is not running!
    echo Please start LetsVPN and connect, then press any key to continue...
    pause >nul
) else (
    echo LetsVPN is running
)

echo.
echo [3/3] Starting historical files download...
echo This may take several minutes, please wait...
echo.

python festbetraege_updater.py download_all

echo.
echo ========================================
echo Historical files download completed!
echo Check update_log.txt for details
echo ========================================
echo.

pause
