@echo off
echo ========================================
echo NHS Drug Tariff Scraper
echo ========================================
echo.

cd /d "%~dp0"

python scraper.py

echo.
echo ========================================
echo Done
echo ========================================
pause
