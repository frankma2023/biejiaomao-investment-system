@echo off
rem Hanako daily update wrapper (scheduled task entry).
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d D:\hanako\investment-system
"C:\Program Files\Python312\python.exe" scripts\daily_update.py >> data\daily_update_console.log 2>&1
