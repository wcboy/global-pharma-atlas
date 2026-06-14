@echo off
REM FR_UCD_HISTO_PRIX - 启动脚本
REM 此批处理文件用于避免路径中的特殊字符问题

cd /d "%~dp0"
"C:\Users\28372\AppData\Local\Microsoft\WindowsApps\python.exe" "check_update.py"
