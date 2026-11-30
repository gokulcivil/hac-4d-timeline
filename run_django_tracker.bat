@echo off
setlocal
cd /d "%~dp0"
set PY=..\.venv\Scripts\python.exe

echo [1/3] Seeding Django SQLite DB (db\tracker.sqlite3) from xer\Baseline R3 Structural Activities.xlsx...
"%PY%" scripts\seed_db.py || goto :err

echo [2/3] Building Full-Project 4D WBS ^& Cuplock Scaffolding Payload (static\viewer\combined_4d_payload.js)...
"%PY%" scripts\build_4d_data.py || goto :err

echo [3/3] Starting Django 4D Timeline ^& Element Progress Tracker on http://127.0.0.1:8000/ ...
start "" http://127.0.0.1:8000/
"%PY%" manage.py runserver 127.0.0.1:8000 --noreload
goto :eof

:err
echo FAILED - check output above.
pause
