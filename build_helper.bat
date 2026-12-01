@echo off
rem KORRIDOR build helper (read-only). Add --demo to see a sample build.
cd /d "%~dp0"
start "" pythonw tools\build_helper.py %*
