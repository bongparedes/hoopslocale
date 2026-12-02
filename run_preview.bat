@echo off
rem Double-click this file to upload a draft copy of the website to Netlify and get a link to share.
rem Needs your Netlify token in netlify_token.txt in this folder.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" build_pages.py
echo.
".venv\Scripts\python.exe" deploy_preview.py
echo.
pause
