@echo off
setlocal
chcp 65001 > nul
echo ===============================================================
echo  Um Futuro Proximo - Publicacao Social (4 Redes Oficiais)
echo  Instagram Reels + TikTok + YouTube Shorts + X.com (@umfuturoproximo)
echo ===============================================================
echo.

cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERRO] Python nao encontrado no PATH do sistema.
    pause
    exit /b 1
)

echo [1/2] Verificando conexoes e credenciais sociais...
python main_social.py status

echo [2/2] Gerando videos 9:16 e publicando nas redes configuradas...
python main_social.py run --max 2
if %errorlevel% neq 0 (
    echo.
    echo [AVISO] Verifique as mensagens acima ou os arquivos gerados em data\social\output\
) else (
    echo.
    echo [SUCESSO] Pipeline social finalizado!
)

echo.
echo ===============================================================
timeout /t 8
endlocal
