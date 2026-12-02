@echo off
rem DEV ONLY (not in the release): test keys that change game memory - F9 boss, F11 finish boss, F10 invincibility, F6 x10.
cd /d "%~dp0"
start "" pythonw tools\dev\devtools.py
