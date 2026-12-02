@echo off
rem Double-click this file to update the website's Scores section (website\data\scores.json).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" fetch_scores.py %*
echo.
pause
