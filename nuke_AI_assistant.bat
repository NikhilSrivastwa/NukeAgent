@echo off
title Nuke AI Assistant

:: Auto-detect the directory where this .bat file lives
:: %~dp0 = drive + path of the batch file (always ends with \)
set "SCRIPT_DIR=%~dp0"

:: Remove trailing backslash for clean display
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

:: Build a forward-slash version for Nuke/Python paths
set "NUKE_PATH=%SCRIPT_DIR:\=/%"

cd /d "%SCRIPT_DIR%"

echo ============================================
echo   Nuke AI Assistant Launcher
echo ============================================
echo.
echo  Location: %SCRIPT_DIR%
echo.
echo  IMPORTANT: Before running this, make sure the
echo  Nuke bridge is running inside Nuke.
echo.
echo  To start the bridge, run this in Nuke's
echo  Script Editor:
echo.
echo   exec(open("%NUKE_PATH%/nuke_bridge.py").read())
echo.
echo ============================================
echo.

python "%SCRIPT_DIR%\main.py"

pause