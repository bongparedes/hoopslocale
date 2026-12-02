@echo off
rem Used by Windows Task Scheduler every day at 2 PM. (For manual runs, use run_cards.bat.)
rem Everything the scripts print is added to logs\run_log.txt as it happens.
rem It's safe to run more than once a day: nights whose games were all final are skipped.
cd /d "%~dp0"
if not exist "logs" mkdir "logs"
set PYTHONIOENCODING=utf-8
rem -u makes Python write each line to the log right away, so a run that gets cut off
rem still shows how far it got.
set PYTHONUNBUFFERED=1
echo ==================== %date% %time% ==================== >> "logs\run_log.txt"

".venv\Scripts\python.exe" -u make_cards.py --scheduled >> "logs\run_log.txt" 2>&1
set CARDS_RESULT=%errorlevel%

".venv\Scripts\python.exe" -u fetch_scores.py >> "logs\run_log.txt" 2>&1

echo ---- finished %time% (cards exit code %CARDS_RESULT%) ---- >> "logs\run_log.txt"
rem Open the output folder only when new cards were made (exit code 0).
if "%CARDS_RESULT%"=="0" if exist "output" start "" "output"
