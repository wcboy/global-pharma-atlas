@echo off
echo ========================================
echo NHS Drug Tariff Scraper - Installation
echo ========================================
echo.

cd /d "%~dp0"

echo [1/3] Checking Python...
python --version
if errorlevel 1 (
    echo Python not found
    pause
    exit /b 1
)
echo Python OK
echo.

echo [2/3] Installing dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo Installation failed
    pause
    exit /b 1
)
echo Dependencies installed
echo.

echo [3/3] Running configuration test...
python test_config.py
echo.

echo ========================================
echo Installation Complete
echo ========================================
echo.
echo Next steps:
echo   1. Run run_scraper.bat to test
echo   2. Run setup_scheduler.py as admin
echo.
pause
