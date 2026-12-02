@echo off
rem Double-click this file to make last night's Hoopslocale stat cards.
cd /d "%~dp0"
".venv\Scripts\python.exe" make_cards.py %*
echo.
if exist "output" start "" "output"
pause
