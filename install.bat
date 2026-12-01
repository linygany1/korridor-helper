@echo off
chcp 65001 >nul
rem KORRIDOR Helper: install the Python libraries it needs (once).
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python не найден. Установите Python 3.11+ с python.org и отметьте "Add python.exe to PATH".
    pause
    exit /b 1
)
python -m pip install --user -r requirements.txt
if errorlevel 1 (
    echo Не удалось установить библиотеки. Смотрите сообщения выше.
    pause
    exit /b 1
)
echo Готово. Запускайте "KORRIDOR Helper.bat".
pause
