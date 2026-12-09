@echo off
chcp 65001 >nul
cd /d "%~dp0"
"%~dp0_portable\python\python.exe" -u "%~dp0_tools\voice_lang.py" status
echo.
pause
