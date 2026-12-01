@echo off
rem KORRIDOR trainer: replays recordings (boss fights) with the current advice logic. Does not touch the game.
cd /d "%~dp0"
start "" pythonw tools\trainer.py
