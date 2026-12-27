@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ======================================================================
echo  PODCAST E AUDIOBOOKS (CLOUDFLARE R2 + MINHA VOZ) - UM FUTURO PROXIMO
echo ======================================================================
python main_podcast.py status
python main_podcast.py preselect
pause
