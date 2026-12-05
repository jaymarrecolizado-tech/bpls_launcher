@echo off
rem Double-click me to run Portal Launcher (no terminal window).
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" main.py
