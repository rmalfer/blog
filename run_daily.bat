@echo off
setlocal
chcp 65001 > nul
echo =======================================================
echo  Portal Um Futuro Proximo - Ingestao Diaria de Noticias
echo =======================================================
echo.

cd /d "%~dp0"

echo [1/4] Verificando ambiente Python...
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERRO] Python nao encontrado no PATH do sistema.
    pause
    exit /b 1
)

echo [2/4] Executando pipeline (Sheets -^> Ollama -^> Supabase)...
python main_supabase.py run
if %errorlevel% neq 0 goto :pipeline_error

echo.
echo [3/4] Verificando novas imagens de capa para envio a Vercel...
where git >nul 2>nul
if %errorlevel% neq 0 (
    echo [AVISO] Git nao encontrado no PATH. Envie public/images/articles manualmente.
    goto :pipeline_done
)

set "HAS_NEW_IMAGES="
for /f "delims=" %%i in ('git status --porcelain public/images/articles') do set "HAS_NEW_IMAGES=1"
if defined HAS_NEW_IMAGES (
    git add -- public/images/articles
    git commit -m "chore(images): add published article covers" -- public/images/articles
    git push origin master
    if %errorlevel% neq 0 (
        echo [AVISO] Falha ao enviar imagens via git push. Verifique sua conexao/chave SSH.
    ) else (
        echo Novas imagens enviadas ao repositorio para deploy automatico na Vercel.
    )
) else (
    echo Nenhuma nova imagem em public/images/articles para enviar.
)

:pipeline_done
echo.
if exist "data\social_tokens.json" (
    echo [4/5] Publicando destaques nas redes sociais ^(@umfuturoproximonews^)...
    python main_social.py run --max 2
) else (
    echo [4/5] Redes sociais: configure data\social_tokens.json ou rode run_social.bat para ativar envio automatico.
)
echo.
echo [5/5] Sucesso! As noticias foram processadas e estao online no portal.
goto :end

:pipeline_error
echo.
echo [ERRO] Ocorreu uma falha durante a execucao do pipeline. Verifique os logs na pasta 'logs/'.

:end
echo.
echo =======================================================
timeout /t 5
endlocal
