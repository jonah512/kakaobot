@echo off
rem Background key harvester (replaces harvester.sh). Double-click, or use Task Scheduler (see README.md).
rem Uses pythonw so no console window stays open; new-key lines go to %LOCALAPPDATA%\kakao-db\harvester.log
cd /d "%~dp0"
if not exist "%LOCALAPPDATA%\kakao-db" mkdir "%LOCALAPPDATA%\kakao-db"
start "" pythonw "%~dp0kakao_db_win.py" harvest --loop 60 --log "%LOCALAPPDATA%\kakao-db\harvester.log"
