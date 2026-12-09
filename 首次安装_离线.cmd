@echo off
chcp 65001 >nul
title WOR 单机离线 - 首次安装
cd /d "%~dp0"

rem ---- 管理员自检：三重探测，避免误判 ----
fltmc >nul 2>&1
if not errorlevel 1 goto :run
net session >nul 2>&1
if not errorlevel 1 goto :run
echo.
echo   需要管理员权限来修改 hosts（把游戏域名指向本机）。
echo   正在请求提权，请在 UAC 窗口点「是」...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b 0

:run
if not exist "%~dp0_portable\python\python.exe" (
  echo [失败] 缺少 _portable\python，整个文件夹要一起复制。
  pause & exit /b 1
)
set "PYTHONPATH=%~dp0_portable"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

echo [1/3] 写入 hosts 重定向 ...
"%~dp0_portable\python\python.exe" -u "%~dp0_tools\install_offline_hosts.py"
if errorlevel 1 (
  echo.
  echo [失败] hosts 写入失败，见上面的提示。
  pause & exit /b 1
)

echo.
echo [2/3] 添加出站防火墙规则（只挡本游戏，不动系统其它程序）...
for %%F in ("%~dp0Watcher of Realms.exe" "%~dp0WORServer.exe" "%~dp0_portable\python\python.exe") do (
  netsh advfirewall firewall delete rule name="WOR-Offline Block %%F" >nul 2>&1
  netsh advfirewall firewall add rule name="WOR-Offline Block %%F" dir=out program="%%~fF" action=block >nul
)
echo       完成

echo.
echo [3/3] 启动服务端 ...
"%~dp0WORServer.exe"
