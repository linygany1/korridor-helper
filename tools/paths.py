"""Where the program's own files live (config, data, logs, runs, recordings).

From source: the project folder (parent of tools/). As an exe (PyInstaller): the folder of the exe, so settings,
journal and extracted game data sit next to it and survive updates. BUNDLE = read-only files packed into the exe.
"""
import os
import sys

FROZEN = bool(getattr(sys, 'frozen', False))
if FROZEN:
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE = getattr(sys, '_MEIPASS', ROOT)
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BUNDLE = ROOT
