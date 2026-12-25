@echo off
title PES 2017 Low-Spec Optimizer
echo Starting safe, reversible PES 2017 low-spec optimizer...
echo Close browsers/Discord/OneDrive first if you want maximum free RAM (3.5/3.9 GB was used!).
echo.
set "SCRIPT_DIR=%~dp0"
set "GAME_DIR="
if exist "%SCRIPT_DIR%PES2017.exe" set "GAME_DIR=%SCRIPT_DIR%"
if "%GAME_DIR%"=="" (
    set /p "GAME_DIR=Enter your PES 2017 folder (or press Enter to optimize currently running game): "
)
if "%GAME_DIR%"=="" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%Optimize_PES2017_LowSpec.ps1" -ApplyNow -CloseBgApps -PauseServices
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%Optimize_PES2017_LowSpec.ps1" -GameDir "%GAME_DIR%" -Launch -CloseBgApps -PauseServices
)
echo.
pause
