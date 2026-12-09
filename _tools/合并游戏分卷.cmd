@echo off
chcp 65001 >nul
title 合并游戏分卷
cd /d "%~dp0"
echo 正在合并游戏分卷...
echo 注意：所有 part 文件必须和本脚本在同一目录
echo.
if not exist game.part002 (
  echo [错误] 没找到 game.part002，请把所有分卷放在本脚本同目录
  pause & exit /b 1
)
copy /b game.part* game_merged.zip
echo.
echo 合并完成: game_merged.zip
echo 请核对 SHA256 是否与 manifest 一致:
certutil -hashfile game_merged.zip SHA256
pause
