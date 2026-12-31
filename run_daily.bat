@echo off
setlocal
chcp 65001 > nul
echo ====================================================================
echo  Portal Um Futuro Proximo - Orquestracao Diaria Completa
echo  Site + Redes Sociais + Muse Sync + Podcast/R2 + AI Intelligence
echo ====================================================================
echo.

cd /d "%~dp0"

echo [1/6] Verificando ambiente Python...
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERRO] Python nao encontrado no PATH do sistema.
    pause
    exit /b 1
)

echo [2/6] Executando pipeline de noticias (Sheets -^> Ollama -^> Supabase)...
python main_supabase.py run
if %errorlevel% neq 0 (
    echo [AVISO] Pipeline de noticias retornou erro. Continuando demais etapas...
)

echo.
echo [2.5/6] Processando oportunidades marcadas na Fila do AI Content Intelligence...
python main_intelligence.py process-queue --max 3
if %errorlevel% neq 0 (
    echo [AVISO] Fila de oportunidades retornou erro em algum item. Continuando demais etapas...
)

echo.
echo [3/6] Verificando novas imagens de capa para envio a Vercel...
where git >nul 2>nul
if %errorlevel% equ 0 (
    set "HAS_NEW_IMAGES="
    for /f "delims=" %%i in ('git status --porcelain public/images/articles') do set "HAS_NEW_IMAGES=1"
    if defined HAS_NEW_IMAGES (
        git add -- public/images/articles
        git commit -m "chore(images): add published article covers" -- public/images/articles
        git push origin master
        if %errorlevel% neq 0 (
            echo [AVISO] Falha ao enviar imagens via git push.
        ) else (
            echo Novas imagens enviadas ao repositorio para deploy automatico na Vercel.
        )
    ) else (
        echo Nenhuma nova imagem em public/images/articles para enviar.
    )
)

echo.
if exist "data\social_tokens.json" (
    echo [4/6] Redes Sociais: atualizando fila de curadoria e publicando itens aprovados...
    python main_social.py sync-queue
    python main_social.py sync-instagram --from-queue --platforms tiktok,youtube --max 5
    python main_social.py run --from-queue --max 2
) else (
    echo [4/6] Redes sociais: data\social_tokens.json ausente. Atualizando fila do portal...
    python main_social.py sync-queue --no-instagram
)

echo.
if exist "data\r2_credentials.json" (
    echo [5/6] Podcast ^& Audiobooks ^(Cloudflare R2 + Minha Voz 1.7B^)...
    python main_podcast.py auto-run --min-radar 3 --min-days 3 --max-narrate 2
) else (
    echo [5/6] Podcast/R2: data\r2_credentials.json ausente. Pulando etapa de audio.
)

echo.
echo [6/6] Atualizando AI Content Intelligence ^(GA4, GSC, Redes e Concorrentes^)...
python main_intelligence.py run

echo.
echo ====================================================================
echo  [CONCLUIDO] Ciclo diario completo finalizado!
echo ====================================================================
timeout /t 5
endlocal
