@echo off
chcp 65001 >nul
cd /d "%~dp0"
python main_podcast.py auto-run --min-radar 3 --max-narrate 2
