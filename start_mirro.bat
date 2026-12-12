@echo off
rem Thin wrapper: the real logic is in Start-Mirro.ps1
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Mirro.ps1" %*
exit /b %errorlevel%
