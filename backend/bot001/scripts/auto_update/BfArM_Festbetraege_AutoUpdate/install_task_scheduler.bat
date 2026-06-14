@echo off
chcp 65001 >nul
REM Install Windows Task Scheduler

echo ========================================
echo Install BfArM Festbetraege Daily Update Task
echo ========================================
echo.

REM Check administrator privileges
net session >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Administrator privileges required!
    echo Please right-click this file and select "Run as administrator"
    echo.
    pause
    exit /b 1
)

echo [1/2] Removing old task if exists...
schtasks /Delete /TN "BfArM_Festbetraege_DailyUpdate" /F >nul 2>&1

echo [2/2] Creating new scheduled task...
schtasks /Create /XML "%~dp0task_scheduler_config.xml" /TN "BfArM_Festbetraege_DailyUpdate"

if errorlevel 1 (
    echo.
    echo [ERROR] Task creation failed!
    pause
    exit /b 1
)

echo.
echo ========================================
echo Task installed successfully!
echo ========================================
echo.
echo Task Name: BfArM_Festbetraege_DailyUpdate
echo Run Time: Daily at 9:00 AM
echo Action: Check and download Festbetraege updates
echo.
echo You can manage this task in Task Scheduler
echo Press Win+R, type taskschd.msc to open
echo.

pause
