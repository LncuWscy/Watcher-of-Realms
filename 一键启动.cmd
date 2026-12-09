@echo off
chcp 65001 >nul
title WOR Local Server
cd /d "%~dp0"
if not exist "%~dp0_portable\python\python.exe" (
  echo [ERROR] _portable\python missing; copy the whole folder.
  pause
  exit /b 1
)
"%~dp0WORServer.exe"
