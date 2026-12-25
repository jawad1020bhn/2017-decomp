@echo off
title Restore PES 2017 Default Windows Settings
echo Restoring original power plan, Game DVR flags, AppCompat flags, and paused services...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Optimize_PES2017_LowSpec.ps1" -Restore
echo.
pause
