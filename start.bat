@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PYTHON_EXE="
where py >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_EXE=py -3"
) else (
    where python >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON_EXE=python"
    ) else (
        echo Python was not found. Install Python 3.10+ and try again.
        pause
        exit /b 1
    )
)

if not exist ".venv" (
    echo Creating virtual environment...
    %PYTHON_EXE% -m venv .venv
)

echo Activating virtual environment...
call .venv\Scripts\activate.bat

echo Upgrading pip...
python -m pip install --upgrade pip

echo Installing requirements...
python -m pip install -r requirements.txt

echo Starting app...
python main.py

if errorlevel 1 (
    echo.
    echo The app exited with an error.
    pause
)
