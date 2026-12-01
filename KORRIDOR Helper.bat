@echo off
chcp 65001 >nul
rem KORRIDOR Helper: build advice window + in-game overlay. Reads the game, never writes to it.
cd /d "%~dp0"
where pythonw >nul 2>nul
if errorlevel 1 (
    echo Python не найден. Установите Python 3.11+ с python.org, затем запустите install.bat.
    pause
    exit /b 1
)
start "" pythonw tools\build_helper.py %*
