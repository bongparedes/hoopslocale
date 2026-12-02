@echo off
rem Double-click this file to rebuild the column and Watch-and-Listen pages after editing them on this PC.
rem (Once the site is on Netlify, this happens automatically when you publish.)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" build_pages.py
echo.
pause
