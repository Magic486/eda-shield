@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 -m eda_shield ui
if errorlevel 1 pause
endlocal
