@echo off
setlocal
cd /d "%~dp0"

:: Prefer the project's virtual environment (Python 3.9 is the supported
:: interpreter). Arguments are passed through, e.g. run.bat --legacy-ui
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

:: Close the installed app (StreamerSuite.exe) first: only one copy can run.
:: Shortcut commands work next to a running app, so they leave it open.
set "APP_EXE=StreamerSuite.exe"
set "SYS=%SystemRoot%\System32"
if /i "%~1"=="--shortcut" goto run_app
if /i "%~1"=="--list-shortcuts" goto run_app
"%SYS%\tasklist.exe" /fi "imagename eq %APP_EXE%" 2>nul | "%SYS%\find.exe" /i "%APP_EXE%" >nul
if errorlevel 1 goto run_app
echo [*] Closing %APP_EXE%...
"%SYS%\taskkill.exe" /f /t /im "%APP_EXE%" >nul 2>&1
"%SYS%\ping.exe" -n 2 127.0.0.1 >nul
"%SYS%\tasklist.exe" /fi "imagename eq %APP_EXE%" 2>nul | "%SYS%\find.exe" /i "%APP_EXE%" >nul
if errorlevel 1 goto run_app
echo [!] Could not close %APP_EXE%. If it runs as administrator, close it from the tray
echo     icon or run this file as administrator.
pause
exit /b 1

:run_app
:: 1. Try to run the application first
"%PY%" main.py %*

:: 2. If it fails, identify the cause and fix it
if %errorlevel% neq 0 (
    echo.
    echo [!] Application failed or Python is missing. Diagnosing...

    :: Check if Python is installed
    "%PY%" --version >nul 2>&1
    if %errorlevel% neq 0 (
        echo [!] Python not found. Installing Python 3.9 via winget...
        winget install Python.Python.3.9 --silent --accept-package-agreements --accept-source-agreements
        if %errorlevel% equ 0 (
            echo [*] Python installed. Please restart this script.
        ) else (
            echo [!] winget failed. Please install Python 3.9 manually from python.org
        )
    ) else (
        :: Python exists, so the error was likely missing libraries
        if exist "requirements.txt" (
            echo [!] Missing libraries detected. Installing requirements...
            "%PY%" -m pip install -r requirements.txt

            echo [*] Retrying application...
            "%PY%" main.py %*
        ) else (
            echo [!] requirements.txt not found. Cannot auto-install libraries.
        )
    )
    pause
)
