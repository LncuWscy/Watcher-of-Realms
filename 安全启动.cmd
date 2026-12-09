@echo off
chcp 65001 >nul
title WOR 安全启动（跳过网络改写注入）
cd /d "%~dp0"
if not exist "%~dp0_portable\python\python.exe" (
  echo 缺少 _portable\python —— 整个文件夹要一起复制
  pause & exit /b 1
)
echo.
echo  安全启动：不往游戏里注入任何脚本。
echo  进不去主城 / 一启动就闪退时，用这个试试。
echo.
set WOR_NO_LOOPBACK=1
set PYTHONPATH=%~dp0_portable
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
"%~dp0_portable\python\python.exe" -u "%~dp0_tools\wor_migrated.py"
pause
