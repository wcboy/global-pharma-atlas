@echo off
chcp 65001 >nul
echo ========================================
echo System Configuration Check
echo ========================================
echo.

cd /d "%~dp0"

echo [1/4] Checking Python...
python --version
if errorlevel 1 (
    echo X Python not installed
    pause
    exit /b 1
)
echo OK Python installed
echo.

echo [2/4] Checking dependencies...
python -c "import requests; import bs4; print('OK Dependencies installed')" 2>nul
if errorlevel 1 (
    echo Installing dependencies...
    pip install -r requirements.txt
)
echo.

echo [3/4] Checking configuration files...
if exist config.json (
    echo OK config.json exists
) else (
    echo X config.json not found
)

if exist pdf_links.json (
    echo OK pdf_links.json exists
) else (
    echo X pdf_links.json not found
)
echo.

echo [4/4] Checking download directory...
set "DOWNLOAD_DIR=C:\Users\28372\OneDrive - TianMiao\_Graduation Design\???\RAW_DATA\DE"
if exist "%DOWNLOAD_DIR%" (
    echo OK Download directory exists
) else (
    echo ! Download directory does not exist, will be created automatically
    mkdir "%DOWNLOAD_DIR%"
)
echo.

echo ========================================
echo System check completed!
echo ========================================
echo.
echo Next steps:
echo 1. Make sure LetsVPN is started and connected
echo 2. Run download_all_files.bat to download historical files
echo 3. Run install_task_scheduler.bat to install scheduled task
echo.

pause
