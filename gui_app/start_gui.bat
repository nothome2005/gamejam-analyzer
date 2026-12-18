@echo off
title Game Jam Analyzer Studio (GUI + AI Scanner)
cd /d "%~dp0.."
echo Starting Game Jam Analyzer Studio with embedded REST API...
echo Open http://127.0.0.1:8080 in your browser.
uv run --with-requirements requirements.txt python -m gui_app --embedded --port 8080
pause
