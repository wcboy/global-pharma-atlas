@echo off
chcp 65001 >nul
REM BfArM Festbetraege Daily Update Script

echo ========================================
echo BfArM Festbetraege Daily Auto Update
echo Time: %date% %time%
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

REM Check and install dependencies
echo [1/3] Checking Python dependencies...
pip show requests >nul 2>&1
if errorlevel 1 (
    echo Installing requests...
    pip install requests
)

pip show beautifulsoup4 >nul 2>&1
if errorlevel 1 (
    echo Installing beautifulsoup4...
    pip install beautifulsoup4
)

echo.
echo [2/3] Checking LetsVPN...
REM Try to start LetsVPN if not running
tasklist /FI "IMAGENAME eq LetsVPN.exe" 2>NUL | find /I /N "LetsVPN.exe">NUL
if errorlevel 1 (
    echo LetsVPN not running, trying to start...
    start "" "C:\Program Files\LetsVPN\LetsVPN.exe" 2>nul
    if errorlevel 1 (
        start "" "C:\Program Files (x86)\LetsVPN\LetsVPN.exe" 2>nul
    )
    echo Waiting for VPN connection... (30 seconds)
    timeout /t 30 /nobreak >nul
) else (
    echo LetsVPN is running
)

echo.
echo [3/3] Running update check...
python festbetraege_updater.py update

echo.
echo ========================================
echo Update check completed
echo ========================================
echo.

REM Pause if manually run
if "%1" neq "scheduled" (
    pause
)
