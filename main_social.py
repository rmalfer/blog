#!/usr/bin/env python3
"""
CLI de Automação de Redes Sociais (Instagram, TikTok, YouTube Shorts e X.com)
Portal Um Futuro Próximo (https://umfuturoproximo.com.br)

Exemplos de uso:
  python main_social.py status
  python main_social.py generate --max 2
  python main_social.py generate --slug robo-humanoide-... --mode clip --video-url "https://youtube.com/watch?v=..."
  python main_social.py flow-pack --max 3
  python main_social.py set-token --platform instagram --token "IGA..."
  python main_social.py auth --platform tiktok --client-key "..." --client-secret "..."
  python main_social.py auth --platform youtube
  python main_social.py auth --platform x --client-id "..." --client-secret "..."
  python main_social.py set-token --platform x --api-key "..." --api-secret "..." --token "..." --token-secret "..."
  python main_social.py run --max 2
  python main_social.py run --platforms youtube,x --max 2
"""

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from src.pipeline_supabase import load_settings, setup_logging
from src.social.google_flow import export_google_flow_pack
from src.social.instagram_publisher import InstagramPublisher
from src.social.instagram_sync import sync_external_instagram_reels
from src.social.media_builder import resolve_article_image
from src.social.oauth_helper import (
    load_social_tokens,
    run_instagram_oauth_flow,
    run_tiktok_oauth_flow,
    run_x_oauth2_flow,
    update_platform_tokens,
)
from src.social.pipeline_social import (
    build_social_assets_for_article,
    fetch_supabase_articles,
    optimize_existing_youtube_shorts,
    run_social_pipeline,
    sync_social_history_to_supabase,
)
from src.social.queue_store import SocialQueueStore
from src.social.script_generator import SocialScriptGenerator
from src.social.tiktok_publisher import TikTokPublisher
from src.social.x_publisher import XPublisher
from src.social.youtube_publisher import YouTubePublisher, run_youtube_oauth_flow


def cmd_status(args):
    settings = load_settings(args.config)
    tokens = load_social_tokens()

    print("\n" + "=" * 64)
    print("📱 STATUS DA AUTOMAÇÃO SOCIAL — @umfuturoproximonews")
    print("=" * 64)

    # 1. FFmpeg & Edge-TTS & yt-dlp
    ffmpeg_ok = shutil.which('ffmpeg') is not None
    print(f"1. FFmpeg (Renderização 9:16 H.264):  {'✅ Instalado' if ffmpeg_ok else '❌ Não encontrado'}")
    for mod, label in [('edge_tts', 'Edge-TTS (Voz Neural pt-BR)'), ('yt_dlp', 'yt-dlp (Extração de Vídeos)'), ('PIL', 'Pillow (Cards & Headers)')]:
        try:
            __import__(mod)
            print(f"   {label:<34} ✅ Pronto")
        except ImportError:
            print(f"   {label:<34} ❌ Ausente (pip install -r requirements.txt)")

    # 2. Ollama & Voicebox (Voz Clonada Local)
    ollama_cfg = settings.get('ollama', {})
    sgen = SocialScriptGenerator(
        base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
        model=ollama_cfg.get('model', 'gemma4:12b'),
    )
    print(f"\n2. Ollama Local ({sgen.model}):      {'✅ Online' if sgen.is_available() else '⚠️ Offline (usará fallback determinístico)'}")

    social_cfg = settings.get('social', {})
    vb_dir = Path(social_cfg.get('voicebox_dir', r'C:\Projetos\voice'))
    from src.social.voicebox_cloner import list_voicebox_profiles, resolve_voicebox_venv_python
    vb_py = resolve_voicebox_venv_python(vb_dir)
    vb_profiles = list_voicebox_profiles(vb_dir)
    vb_prof_names = ", ".join(f"{p['name']} ({p['language']})" for p in vb_profiles) if vb_profiles else "nenhum"
    vb_accel = "GPU CUDA (.venv_voice_gpu)" if (vb_py and '.venv_voice_gpu' in str(vb_py)) else "CPU (Voicebox venv)"
    print(f"   Voicebox Clonagem ({social_cfg.get('tts_provider', 'voicebox')}):  {'✅ Pronto' if (vb_py and vb_profiles) else '⚠️ Não encontrado'} [{vb_accel}]")
    print(f"      -> Perfil padrão: '{social_cfg.get('voicebox_profile', 'Minha Voz')}' | Modelo: Qwen3-TTS {social_cfg.get('voicebox_model_size', '0.6B')} | Ritmo: {social_cfg.get('voicebox_speed', 1.04)}x")
    print(f"      -> Perfis salvos em {vb_dir}: {vb_prof_names}")

    # 3. Instagram Graph API
    ig_tok = tokens.get('instagram', {})
    ig_pub = InstagramPublisher(
        access_token=ig_tok.get('access_token', ''),
        ig_user_id=ig_tok.get('ig_user_id', ''),
    )
    print("\n3. Instagram Graph API (@umfuturoproximonews):")
    if not ig_pub.is_configured():
        print("   ⚠️ Token ainda não configurado.")
        print("      -> Gere no painel Meta (Instagram -> API setup -> Generate access token)")
        print("      -> Salve com: python main_social.py set-token --platform instagram --token SEU_TOKEN")
    else:
        try:
            info = ig_pub.resolve_account_info()
            print(f"   ✅ Conectado! @{info.get('username')} (ID: {info.get('ig_user_id')} | Tipo: {info.get('account_type', 'Business')})")
        except Exception as e:
            print(f"   ❌ Token configurado, mas falhou na validação: {e}")

    # 4. TikTok Content Posting API v2
    tt_tok = tokens.get('tiktok', {})
    tt_pub = TikTokPublisher(
        client_key=tt_tok.get('client_key', ''),
        client_secret=tt_tok.get('client_secret', ''),
        access_token=tt_tok.get('access_token', ''),
        refresh_token=tt_tok.get('refresh_token', ''),
        expires_at=float(tt_tok.get('expires_at') or 0.0),
        on_token_refreshed=lambda updated: update_platform_tokens('tiktok', updated),
    )
    print("\n4. TikTok Content Posting API v2 (@umfuturoproximonews):")
    if not tt_pub.is_configured():
        print("   ⚠️ Credenciais OAuth ainda não configuradas.")
        print("      -> Autentique com: python main_social.py auth --platform tiktok --client-key KEY --client-secret SECRET")
    else:
        try:
            cinfo = tt_pub.query_creator_info()
            privs = cinfo.get('privacy_level_options', [])
            pub_ready = 'PUBLIC_TO_EVERYONE' in privs
            mode_msg = "Direct Post Público liberado" if pub_ready else "Modo Inbox / Sandbox ativo (envia rascunho pro app TikTok)"
            print(f"   ✅ Conectado! Nickname: {cinfo.get('creator_nickname') or '@umfuturoproximonews'} | {mode_msg}")
        except Exception as e:
            print(f"   ❌ Token configurado, mas falhou na consulta: {e}")

    # 5. YouTube Data API v3 (Shorts + Descrição + Comentário)
    yt_pub = YouTubePublisher()
    print("\n5. YouTube Data API v3 (YouTube Shorts):")
    if not yt_pub.is_configured():
        print("   ⚠️ Canal YouTube ainda não autenticado.")
        print("      -> Ative 'YouTube Data API v3' no Google Cloud Console (mesmo projeto do client_secret.json)")
        print("      -> Autentique com: python main_social.py auth --platform youtube")
    else:
        try:
            yinfo = yt_pub.get_channel_info()
            handle = yinfo.get('custom_url') or yinfo.get('title')
            print(
                f"   ✅ Conectado! {yinfo.get('title')} ({handle} | ID: {yinfo.get('channel_id')} | "
                f"{yinfo.get('videos', 0)} vídeos)"
            )
        except Exception as e:
            print(f"   ❌ Token YouTube encontrado, mas falhou na validação: {e}")

    # 6. X.com API v2 (@umfuturoproximo)
    x_tok = tokens.get('x', {})
    x_pub = XPublisher(
        client_id=x_tok.get('client_id', ''),
        client_secret=x_tok.get('client_secret', ''),
        access_token=x_tok.get('access_token', ''),
        refresh_token=x_tok.get('refresh_token', ''),
        expires_at=float(x_tok.get('expires_at') or 0.0),
        api_key=x_tok.get('api_key', ''),
        api_secret=x_tok.get('api_secret', ''),
        access_token_1a=x_tok.get('access_token_1a', ''),
        access_token_secret_1a=x_tok.get('access_token_secret_1a', ''),
        username=x_tok.get('username') or social_cfg.get('x_handle', '@umfuturoproximo'),
        on_token_refreshed=lambda updated: update_platform_tokens('x', updated),
    )
    x_auto_publish = bool(social_cfg.get('x_auto_publish', False))
    print("\n6. X.com API v2 (@umfuturoproximo):")
    if not x_auto_publish:
        print("   ⏸️ Publicação automática via API DESLIGADA (x_auto_publish: false em config/settings.yaml).")
        print("      -> Os posts prontos para copiar e colar são gerados automaticamente em: data/social/POSTS_X_MANUAL.md")
    if not x_pub.is_configured():
        print("   ⚠️ Credenciais do X.com ainda não configuradas.")
        print("      -> OAuth 2.0 PKCE (recomendado): python main_social.py auth --platform x --client-id CLIENT_ID --client-secret CLIENT_SECRET")
        print("      -> OAuth 1.0a (4 chaves):        python main_social.py set-token --platform x --api-key KEY --api-secret SECRET --token ACCESS_TOKEN --token-secret ACCESS_SECRET")
    else:
        try:
            xinfo = x_pub.get_me()
            if xinfo.get('username') and xinfo.get('username') != x_tok.get('username'):
                update_platform_tokens('x', {'username': xinfo['username']})
            mode_note = " | Modo: Documento Manual" if not x_auto_publish else ""
            print(
                f"   ✅ Autenticado! @{xinfo.get('username') or 'umfuturoproximo'} "
                f"(Nome: {xinfo.get('name', '-')} | Auth: {x_pub.auth_mode().upper()}{mode_note})"
            )
        except Exception as e:
            print(f"   ❌ Credenciais X.com configuradas ({x_pub.auth_mode().upper()}), mas falhou na validação: {e}")

    print("=" * 64 + "\n")
    return 0


def cmd_generate(args):
    settings = load_settings(args.config)
    setup_logging(settings)

    print("\n🎬 GERANDO VÍDEOS 9:16 E CARDS SOCIAIS LOCALMENTE (MODO PREVIEW)...\n")
    summary = run_social_pipeline(
        settings_path=args.config,
        slug=args.slug,
        max_items=args.max,
        mode=args.mode,
        platforms='all',
        video_override=args.video_url or args.video_file or '',
        voice=args.voice or '',
        tts_provider=args.tts_provider or '',
        voicebox_profile=args.voice_profile or '',
        voicebox_model_size=args.voice_model or '',
        voicebox_speed=args.voice_speed,
        include_drafts=args.include_drafts,
        dry_run=True,
        force=True,
    )

    print("\n" + "=" * 64)
    print(f"✅ PACOTES GERADOS (4 REDES): {summary['processed']} | ERROS: {summary['errors']}")
    for item in summary['items']:
        print(f"   • [{item.get('mode_used', 'erro')}] {item['title']}")
        if item.get('reel_mp4'):
            print(f"     🎥 Vídeo 9:16 (IG/TikTok/Shorts/X): {item['reel_mp4']}")
        if item.get('caption_youtube_file'):
            print(f"     ▶️ Copy YouTube Shorts:             {item['caption_youtube_file']}")
        if item.get('post_x_file'):
            print(f"     𝕏  Copy X.com:                      {item['post_x_file']}")
        if item.get('error'):
            print(f"     ❌ Erro: {item['error']}")
    print("=" * 64 + "\n")
    return 0 if summary['errors'] == 0 else 1


def cmd_run(args):
    settings = load_settings(args.config)
    setup_logging(settings)

    approved_queue = None
    if getattr(args, 'from_queue', False) and not args.slug and not args.force:
        qstore = SocialQueueStore(settings=settings)
        approved_queue = qstore.get_approved_map(source_origin='portal')
        print(f"📋 Modo Fila Aprovada ativo: {len(approved_queue)} matéria(s) do portal com aval no painel.")
        if not approved_queue:
            print("   ℹ️ Nenhuma matéria do portal aprovada em /futuroadmin/social. Nada será publicado agora.\n")
            return 0

    summary = run_social_pipeline(
        settings_path=args.config,
        slug=args.slug,
        max_items=args.max,
        mode=args.mode,
        platforms=args.platforms,
        ig_format=args.ig_format,
        tiktok_mode=args.tiktok_mode,
        yt_privacy=args.yt_privacy or '',
        yt_post_comment=False if args.yt_no_comment else None,
        yt_publish_now=bool(getattr(args, 'yt_now', False)),
        x_format=args.x_format or '',
        x_link_mode=args.x_link_mode or '',
        video_override=args.video_url or args.video_file or '',
        voice=args.voice or '',
        tts_provider=args.tts_provider or '',
        voicebox_profile=args.voice_profile or '',
        voicebox_model_size=args.voice_model or '',
        voicebox_speed=args.voice_speed,
        include_drafts=args.include_drafts,
        dry_run=args.dry_run,
        force=args.force,
        approved_queue=approved_queue,
    )
    if not args.dry_run and summary.get('processed', 0) > 0:
        try:
            SocialQueueStore(settings=settings).sync_candidates(scan_instagram=False)
        except Exception:
            pass

    print("\n" + "=" * 64)
    print("📊 RESUMO DA PUBLICAÇÃO SOCIAL (4 REDES — UM FUTURO PRÓXIMO)")
    print("=" * 64)
    print(f"   Matérias processadas:     {summary['processed']}")
    print(f"   Publicadas no Instagram:  {summary['published_instagram']}")
    print(f"   Enviadas ao TikTok:       {summary['published_tiktok']}")
    print(f"   Publicadas no YouTube:    {summary['published_youtube']}")
    print(f"   Publicadas no X.com:      {summary['published_x']}")
    print(f"   Erros:                    {summary['errors']}")
    for item in summary['items']:
        print(f"\n   📝 {item['title']} [{item.get('mode_used', '-')}]")
        if item.get('reel_mp4'):
            print(f"      🎥 MP4: {item['reel_mp4']}")
        if item.get('instagram'):
            print(f"      📸 Instagram: {item['instagram']}")
        if item.get('instagram_error'):
            print(f"      ⚠️ IG Erro:   {item['instagram_error']}")
        if item.get('tiktok'):
            print(f"      🎵 TikTok:    {item['tiktok']}")
            if item.get('tiktok_mode') == 'inbox' and item.get('tiktok_caption'):
                print("      📋 Legenda pronta para colar no app TikTok (modo Inbox não envia descrição via API):")
                print("      " + "-" * 56)
                for line in item['tiktok_caption'].splitlines():
                    print(f"      {line}")
                print("      " + "-" * 56)
                try:
                    subprocess.run(['clip'], input=item['tiktok_caption'], text=True, encoding='utf-8', check=False)
                    print("      ✅ Legenda copiada automaticamente para a área de transferência (Ctrl+V).")
                except Exception:
                    pass
        if item.get('tiktok_error'):
            print(f"      ⚠️ TT Erro:   {item['tiktok_error']}")
        if item.get('youtube'):
            yt_extra = f" | privacidade={item.get('youtube_privacy', '-')}" if item.get('youtube_privacy') else ""
            sched_extra = f" | agendado={item.get('youtube_scheduled_at')}" if item.get('youtube_scheduled_at') else ""
            thumb_extra = f" | capa={item.get('youtube_thumbnail_status')}" if item.get('youtube_thumbnail_status') else ""
            cmt_extra = f" | comentário={item.get('youtube_comment_status', '-')}" if item.get('youtube_comment_status') else ""
            print(f"      ▶️ YouTube:   {item['youtube']}{yt_extra}{sched_extra}{thumb_extra}{cmt_extra}")
            if item.get('youtube_locked_private'):
                print("      ⚠️ Aviso YouTube: projeto Google Cloud não auditado travou o Short como PRIVADO.")
                print("         -> Altere para Público em 1 clique no YouTube Studio (studio.youtube.com).")
        if item.get('youtube_error'):
            print(f"      ⚠️ YT Erro:   {item['youtube_error']}")
        if item.get('x'):
            if str(item['x']).startswith('manual_doc:'):
                doc_p = str(item['x']).split('manual_doc:', 1)[1]
                print(f"      𝕏  X.com:     📝 Salvo para postagem manual em {doc_p}")
            else:
                x_extra = f" | mídia={item.get('x_media', '-')}" if item.get('x_media') else ""
                rep_extra = f" | reply={item.get('x_reply_id')}" if item.get('x_reply_id') else ""
                print(f"      𝕏  X.com:     {item['x']}{x_extra}{rep_extra}")
        if item.get('x_error'):
            print(f"      ⚠️ X Erro:    {item['x_error']}")
    print("=" * 64 + "\n")
    return 0 if summary['errors'] == 0 else 1


def cmd_flow_pack(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    articles = fetch_supabase_articles(
        settings=settings,
        slug=args.slug,
        include_drafts=args.include_drafts or bool(args.slug),
        limit=args.max,
    )
    ollama_cfg = settings.get('ollama', {})
    portal_url = settings.get('portal', {}).get('base_url', 'https://umfuturoproximo.com.br')
    sgen = SocialScriptGenerator(
        base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
        model=ollama_cfg.get('model', 'gemma4:12b'),
        portal_base_url=portal_url,
    )

    print(f"\n✨ Exportando pacotes Google Flow para {len(articles)} notícia(s)...\n")
    for art in articles:
        pkg = sgen.generate_package(art)
        cover = resolve_article_image(art, portal_base_url=portal_url)
        out = export_google_flow_pack(art, pkg, cover_image_path=cover)
        print(f"   ✅ {art['title']}")
        print(f"      📄 Roteiro/Prompt Flow: {out['markdown_path']}")
        if out['reference_png']:
            print(f"      🖼️ Imagem Real (Frames-to-Video): {out['reference_png']}")
        print(f"      📥 Salvar vídeo gerado em: {out['inbox_target']}\n")
    return 0


def cmd_set_token(args):
    if args.platform == 'instagram':
        payload = {'access_token': args.token.strip()}
        if args.ig_user_id:
            payload['ig_user_id'] = args.ig_user_id.strip()
        if args.app_id:
            payload['app_id'] = args.app_id.strip()
        if args.app_secret:
            payload['app_secret'] = args.app_secret.strip()
        update_platform_tokens('instagram', payload)
        saved_ig = load_social_tokens().get('instagram', {})
        resolved_ig_id = payload.get('ig_user_id') or saved_ig.get('ig_user_id', '')
        pub = InstagramPublisher(access_token=payload['access_token'], ig_user_id=resolved_ig_id)
        try:
            info = pub.resolve_account_info()
            if info.get('ig_user_id'):
                update_platform_tokens('instagram', {'ig_user_id': info['ig_user_id'], 'username': info.get('username', '')})
            print(f"\n✅ Token Instagram validado e salvo! Conta: @{info.get('username')} (ID: {info.get('ig_user_id')})\n")
        except Exception as e:
            print(f"\n⚠️ Token salvo em data/social_tokens.json, porém a validação retornou: {e}\n")
        return 0

    if args.platform == 'tiktok':
        payload = {}
        if args.token:
            payload['access_token'] = args.token.strip()
        if args.refresh_token:
            payload['refresh_token'] = args.refresh_token.strip()
        if args.client_key:
            payload['client_key'] = args.client_key.strip()
        if args.client_secret:
            payload['client_secret'] = args.client_secret.strip()
        update_platform_tokens('tiktok', payload)
        print("\n✅ Credenciais TikTok salvas em data/social_tokens.json!\n")
        return 0

    if args.platform == 'x':
        payload = {}
        if args.api_key:
            payload['api_key'] = args.api_key.strip()
        if args.api_secret:
            payload['api_secret'] = args.api_secret.strip()
        if args.token_secret:
            if args.token:
                payload['access_token_1a'] = args.token.strip()
            payload['access_token_secret_1a'] = args.token_secret.strip()
        else:
            if args.token:
                payload['access_token'] = args.token.strip()
        if args.refresh_token:
            payload['refresh_token'] = args.refresh_token.strip()
        if args.client_id:
            payload['client_id'] = args.client_id.strip()
        if args.client_secret:
            payload['client_secret'] = args.client_secret.strip()
        if args.username:
            payload['username'] = args.username.strip().lstrip('@')
        update_platform_tokens('x', payload)

        saved_x = load_social_tokens().get('x', {})
        x_pub = XPublisher(
            client_id=saved_x.get('client_id', ''),
            client_secret=saved_x.get('client_secret', ''),
            access_token=saved_x.get('access_token', ''),
            refresh_token=saved_x.get('refresh_token', ''),
            expires_at=float(saved_x.get('expires_at') or 0.0),
            api_key=saved_x.get('api_key', ''),
            api_secret=saved_x.get('api_secret', ''),
            access_token_1a=saved_x.get('access_token_1a', ''),
            access_token_secret_1a=saved_x.get('access_token_secret_1a', ''),
            username=saved_x.get('username', ''),
        )
        try:
            me = x_pub.get_me()
            if me.get('username'):
                update_platform_tokens('x', {'username': me['username'], 'user_id': me.get('id', '')})
            print(f"\n✅ Credenciais X.com validadas e salvas! Conta: @{me.get('username')} (Auth: {x_pub.auth_mode().upper()})\n")
        except Exception as e:
            print(f"\n⚠️ Credenciais X.com salvas em data/social_tokens.json, porém a validação retornou: {e}\n")
        return 0
    return 1


def cmd_auth(args):
    tokens = load_social_tokens()
    if args.platform == 'tiktok':
        tt = tokens.get('tiktok', {})
        ckey = args.client_key or tt.get('client_key') or input("TikTok Client Key: ").strip()
        csec = args.client_secret or tt.get('client_secret') or input("TikTok Client Secret: ").strip()
        saved = run_tiktok_oauth_flow(
            client_key=ckey,
            client_secret=csec,
            redirect_uri=args.redirect_uri or 'http://127.0.0.1:9876/callback/',
        )
        print(f"\n✅ TikTok autenticado com sucesso! Open ID: {saved.get('open_id')}\n")
        return 0

    if args.platform == 'instagram':
        ig = tokens.get('instagram', {})
        aid = args.app_id or ig.get('app_id') or input("Instagram App ID: ").strip()
        asec = args.app_secret or ig.get('app_secret') or input("Instagram App Secret: ").strip()
        saved = run_instagram_oauth_flow(
            app_id=aid,
            app_secret=asec,
            redirect_uri=args.redirect_uri or 'https://umfuturoproximo.com.br/auth/social-callback',
            manual_code=args.code,
        )
        print(f"\n✅ Instagram autenticado com sucesso! IG User ID: {saved.get('ig_user_id')}\n")
        return 0

    if args.platform == 'youtube':
        info = run_youtube_oauth_flow()
        if info.get('channel_id'):
            print(f"\n✅ YouTube autenticado com sucesso! Canal: {info.get('title')} ({info.get('custom_url') or info.get('channel_id')})\n")
        else:
            print(f"\n✅ Token YouTube salvo em {info.get('token_file')}! (Aviso na leitura do canal: {info.get('warning', '-')})\n")
        return 0

    if args.platform == 'x':
        x_cfg = tokens.get('x', {})
        cid = args.client_id or x_cfg.get('client_id') or input("X.com OAuth 2.0 Client ID: ").strip()
        csec = args.client_secret or x_cfg.get('client_secret') or input("X.com OAuth 2.0 Client Secret (enter se Public Client): ").strip()
        saved = run_x_oauth2_flow(
            client_id=cid,
            client_secret=csec,
            redirect_uri=args.redirect_uri or 'http://127.0.0.1:9876/callback/',
            manual_code=args.code,
        )
        print(f"\n✅ X.com autenticado com sucesso! Conta: @{saved.get('username') or 'umfuturoproximo'}\n")
        return 0
    return 1


def cmd_test_voice(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    social_cfg = settings.get('social', {})
    vb_dir = Path(social_cfg.get('voicebox_dir', r'C:\Projetos\voice'))
    profile = args.profile or social_cfg.get('voicebox_profile', 'Minha Voz')
    speed = args.speed if args.speed is not None else float(social_cfg.get('voicebox_speed', 1.04))

    sample_text = args.text or (
        "Os novos robôs humanoides já combinam sensores LiDAR, câmeras de alta velocidade e pele tátil "
        "para manter o equilíbrio e manipular objetos frágeis com precisão. "
        "Leia a análise completa no portal Um Futuro Próximo, com link direto na nossa bio."
    )

    out_dir = Path(__file__).resolve().parent / 'data' / 'social' / 'voice_tests'
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = ['0.6B', '1.7B'] if args.model_size == 'both' else [args.model_size]

    from src.social.voicebox_cloner import polish_voice_wav_to_mp3, synthesize_cloned_voice_wav

    print(f"\n🎙️ TESTANDO VOZ CLONADA '{profile}' (modelos: {', '.join(sizes)} | velocidade: {speed:.2f}x)...\n")
    for sz in sizes:
        wav_path = out_dir / f"teste_{sz}.wav"
        mp3_path = out_dir / f"teste_{sz}_broadcast.mp3"
        meta = synthesize_cloned_voice_wav(
            text=sample_text,
            output_wav=wav_path,
            voicebox_dir=vb_dir,
            profile=profile,
            model_size=sz,
            language=social_cfg.get('voicebox_language', 'pt'),
        )
        polish_voice_wav_to_mp3(wav_path, mp3_path, speed=speed)
        print(f"   ✅ Modelo Qwen3-TTS {sz} ({meta.get('device', '?')}):")
        print(f"      ⏱️ Tempo de geração: {meta.get('total_seconds', '?')}s (carga={meta.get('load_seconds', '?')}s, síntese={meta.get('gen_seconds', '?')}s)")
        print(f"      🔊 WAV original:     {wav_path} ({meta.get('duration_seconds', '?')}s)")
        print(f"      📻 MP3 broadcast:    {mp3_path}\n")
    return 0


def cmd_sync_site(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    print("\n🌐 SINCRONIZANDO LINKS DAS REDES SOCIAIS (social_history.json -> SUPABASE)...\n")
    res = sync_social_history_to_supabase(settings)
    for item in res['details']:
        icon = '✅' if item['ok'] else '❌'
        print(f"   {icon} {item['slug']} -> {', '.join(item['platforms'])}")
    print(f"\nResumo: {res['synced']} sincronizados | {res['skipped']} ignorados | {res['failed']} erros.\n")
    return 0 if res['failed'] == 0 else 1


def cmd_sync_queue(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    print("\n📋 SINCRONIZANDO FILA DE CURADORIA SOCIAL (Portal + Instagram/Muse -> Supabase)...\n")
    store = SocialQueueStore(settings=settings)
    res = store.sync_candidates(
        limit_articles=args.limit_articles,
        limit_ig=args.limit_ig,
        scan_instagram=not args.no_instagram,
    )
    print("=" * 68)
    print(f"   Total na fila:           {res['total_items']}")
    print(f"   Novos do Portal:         {res['portal_added']}")
    print(f"   Reels IG escaneados:     {res['muse_scanned']} (novos Muse: {res['muse_added']})")
    print(f"   🕒 Pendentes de aval:    {res['pending_count']}")
    print(f"   ✅ Aprovados na fila:    {res['approved_count']}")
    print(f"   🚫 Ignorados:            {res['skipped_count']}")
    if res.get('last_instagram_scan_error'):
        print(f"   ⚠️ Aviso Instagram:      {res['last_instagram_scan_error']}")
    print("=" * 68 + "\n")
    return 0


def cmd_sync_instagram(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    mode_label = "DRY-RUN (PREVIEW)" if args.dry_run else "CROSS-POST AUTOMÁTICO"
    print(f"\n🔄 DETECTANDO VÍDEOS EXTERNOS (MUSE) NO INSTAGRAM — {mode_label}...\n")

    approved_queue = None
    if getattr(args, 'from_queue', False) and not args.url and not args.force:
        qstore = SocialQueueStore(settings=settings)
        approved_queue = qstore.get_approved_map(source_origin='muse')
        print(f"📋 Modo Fila Aprovada ativo: {len(approved_queue)} vídeo(s) do Instagram/Muse com aval no painel.")
        if not approved_queue:
            print("   ℹ️ Nenhum vídeo do Instagram/Muse aprovado em /futuroadmin/social. Nada será publicado agora.\n")
            return 0

    res = sync_external_instagram_reels(
        settings_path=args.config,
        platforms=args.platforms,
        max_items=args.max,
        limit_scan=args.scan_limit,
        tiktok_mode=args.tiktok_mode,
        yt_privacy=args.yt_privacy or '',
        yt_post_comment=False if args.yt_no_comment else None,
        yt_publish_now=bool(getattr(args, 'yt_now', False)),
        only_url=args.url,
        dry_run=args.dry_run,
        force=args.force,
        approved_queue=approved_queue,
    )
    if not args.dry_run and res.get('processed', 0) > 0:
        try:
            SocialQueueStore(settings=settings).sync_candidates(scan_instagram=False)
        except Exception:
            pass

    print("=" * 68)
    print(
        f"📲 Reels analisados: {res['scanned_reels']} | "
        f"Portal ignorados: {res['skipped_portal']} | "
        f"Externos (Muse): {res['external_detected']} | "
        f"Já em dia: {res['skipped_up_to_date']}"
    )
    print(
        f"🚀 Processados: {res['processed']} | "
        f"TikTok: {res['published_tiktok']} | "
        f"YouTube Shorts: {res['published_youtube']} | "
        f"Erros: {res['errors']}"
    )
    for item in res['items']:
        print(f"\n   • [{item['slug']}] {item['title']}")
        print(f"     📸 Instagram: {item['instagram_url']}")
        if args.dry_run:
            dests = []
            if item.get('needs_tiktok'):
                dests.append('TikTok')
            if item.get('needs_youtube'):
                dests.append('YouTube Shorts')
            print(f"     🎯 Pendente para: {', '.join(dests)} | MP4 disponível via API: {'✅' if item.get('has_media_url') else '❌'}")
            if item.get('yt_title'):
                print(f"     ▶️ Título Shorts: {item['yt_title']}")
        else:
            if item.get('tiktok'):
                print(f"     🎵 TikTok:   {item['tiktok']}")
            if item.get('youtube'):
                print(f"     ▶️ YouTube:  {item['youtube']}")
            if item.get('error'):
                print(f"     ❌ Erro:     {item['error']}")
    if not res['items']:
        print("\n   ✅ Nenhum vídeo externo/Muse pendente para publicar.")
    print("=" * 68 + "\n")
    return 0 if res['errors'] == 0 else 1


def cmd_optimize_youtube(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    mode_lbl = "DRY-RUN (PREVIEW)" if args.dry_run else "ATUALIZAÇÃO AO VIVO VIA YOUTUBE API"
    print(f"\n🚀 OTIMIZANDO YOUTUBE SHORTS JÁ PUBLICADOS — {mode_lbl}...\n")
    res = optimize_existing_youtube_shorts(
        settings_path=args.config,
        dry_run=args.dry_run,
        upload_thumbnails=not args.no_thumbnails,
    )
    print("=" * 72)
    print(
        f"▶️ Total: {res['total']} | Atualizados: {res['updated']} | "
        f"Capas enviadas: {res['thumbnails_uploaded']} | Erros: {res['errors']}"
    )
    for it in res['items']:
        th = f" | capa={it.get('thumbnail_status', '-')}" if it.get('thumbnail_status') else ""
        syn = f" | IA={it.get('contains_synthetic_media')}" if 'contains_synthetic_media' in it else ""
        print(f"   • [{it['video_id']}] ({it['title_len']}c) {it['new_title']}")
        print(f"     status={it['status']}{syn}{th}")
    print("=" * 72 + "\n")
    return 0 if res['errors'] == 0 else 1


def main():
    parser = argparse.ArgumentParser(
        description='Automação de Vídeos Curtos & Posts nas 4 redes: Instagram, TikTok, YouTube Shorts e X.com'
    )
    sub = parser.add_subparsers(dest='command')

    # status
    p_status = sub.add_parser('status', help='Verifica status das APIs (Meta, TikTok, YouTube, X), FFmpeg, Voz e Ollama')
    p_status.add_argument('--config', default=None)
    p_status.set_defaults(func=cmd_status)

    # generate (preview local)
    p_gen = sub.add_parser('generate', help='Gera vídeos 9:16, carrossel 4:5 e legendas das 4 redes localmente sem publicar')
    p_gen.add_argument('--slug', default=None, help='Slug específico da notícia')
    p_gen.add_argument('--max', type=int, default=2, help='Quantidade de notícias para gerar (padrão: 2)')
    p_gen.add_argument('--mode', choices=['auto', 'clip', 'reel', 'flow'], default='auto')
    p_gen.add_argument('--video-url', default=None, help='URL explícita de vídeo (YouTube, X, MP4) para recortar')
    p_gen.add_argument('--video-file', default=None, help='Arquivo de vídeo local (ex: exportado do Google Flow)')
    p_gen.add_argument('--voice', default=None, help='Voz Edge-TTS de fallback (ex: pt-BR-AntonioNeural)')
    p_gen.add_argument('--tts-provider', choices=['voicebox', 'edge'], default=None, help='Motor de voz: voicebox (sua voz clonada) ou edge')
    p_gen.add_argument('--voice-profile', default=None, help="Perfil do Voicebox (padrão: 'Minha Voz')")
    p_gen.add_argument('--voice-model', choices=['0.6B', '1.7B'], default=None, help='Tamanho do modelo Qwen3-TTS (0.6B ou 1.7B)')
    p_gen.add_argument('--voice-speed', type=float, default=None, help='Ritmo da voz clonada (ex.: 1.00 natural, 1.04 dinâmico)')
    p_gen.add_argument('--include-drafts', action='store_true', help='Incluir artigos em rascunho no Supabase')
    p_gen.add_argument('--config', default=None)
    p_gen.set_defaults(func=cmd_generate)

    # run (geração + upload oficial via API)
    p_run = sub.add_parser('run', help='Gera os ativos e publica via API no Instagram, TikTok, YouTube Shorts e X.com')
    p_run.add_argument('--slug', default=None)
    p_run.add_argument('--max', type=int, default=2)
    p_run.add_argument('--mode', choices=['auto', 'clip', 'reel', 'flow'], default='auto')
    p_run.add_argument(
        '--platforms',
        default='all',
        help='Redes destino: all, instagram, tiktok, youtube, x ou lista separada por vírgula (ex.: youtube,x)',
    )
    p_run.add_argument('--ig-format', choices=['reel', 'carousel', 'both'], default='reel')
    p_run.add_argument('--tiktok-mode', choices=['auto', 'direct', 'inbox'], default='auto')
    p_run.add_argument('--yt-privacy', choices=['public', 'unlisted', 'private'], default=None, help='Privacidade do YouTube Short (padrão: public)')
    p_run.add_argument('--yt-no-comment', action='store_true', help='Não postar o 1º comentário automático no YouTube Short')
    p_run.add_argument('--yt-now', action='store_true', help='Publica imediatamente no YouTube em vez de agendar no próximo horário fixo')
    p_run.add_argument('--x-format', choices=['video', 'image', 'text'], default=None, help='Formato no X.com: video (padrão), image ou text')
    p_run.add_argument('--x-link-mode', choices=['inline', 'reply'], default=None, help='Link do portal no X.com: inline (no post principal) ou reply (na resposta)')
    p_run.add_argument('--video-url', default=None)
    p_run.add_argument('--video-file', default=None)
    p_run.add_argument('--voice', default=None)
    p_run.add_argument('--tts-provider', choices=['voicebox', 'edge'], default=None)
    p_run.add_argument('--voice-profile', default=None)
    p_run.add_argument('--voice-model', choices=['0.6B', '1.7B'], default=None)
    p_run.add_argument('--voice-speed', type=float, default=None)
    p_run.add_argument('--include-drafts', action='store_true')
    p_run.add_argument('--dry-run', action='store_true')
    p_run.add_argument('--force', action='store_true', help='Republica mesmo se já marcado no histórico')
    p_run.add_argument('--from-queue', action='store_true', help='Publica apenas itens aprovados na fila (/futuroadmin/social)')
    p_run.add_argument('--config', default=None)
    p_run.set_defaults(func=cmd_run)

    # test-voice
    p_tv = sub.add_parser('test-voice', help='Gera áudios de teste na sua voz clonada (Voicebox) para validação')
    p_tv.add_argument('--profile', default=None, help="Nome ou ID do perfil salvo no Voicebox (padrão: 'Minha Voz')")
    p_tv.add_argument('--model-size', choices=['0.6B', '1.7B', 'both'], default='both')
    p_tv.add_argument('--text', default=None, help='Texto customizado para o teste')
    p_tv.add_argument('--speed', type=float, default=None, help='Velocidade final do MP3 broadcast (ex: 1.0 ou 1.04)')
    p_tv.add_argument('--config', default=None)
    p_tv.set_defaults(func=cmd_test_voice)

    # flow-pack
    p_flow = sub.add_parser('flow-pack', help='Gera pacotes de prompts e imagem de referência para o Google Flow')
    p_flow.add_argument('--slug', default=None)
    p_flow.add_argument('--max', type=int, default=3)
    p_flow.add_argument('--include-drafts', action='store_true')
    p_flow.add_argument('--config', default=None)
    p_flow.set_defaults(func=cmd_flow_pack)

    # set-token
    p_tok = sub.add_parser('set-token', help='Salva token/credenciais diretamente em data/social_tokens.json')
    p_tok.add_argument('--platform', choices=['instagram', 'tiktok', 'x'], required=True)
    p_tok.add_argument('--token', default='')
    p_tok.add_argument('--token-secret', default='', help='OAuth 1.0a Access Token Secret (para X.com)')
    p_tok.add_argument('--refresh-token', default='')
    p_tok.add_argument('--ig-user-id', default='')
    p_tok.add_argument('--app-id', default='')
    p_tok.add_argument('--app-secret', default='')
    p_tok.add_argument('--client-id', default='', help='OAuth 2.0 Client ID (para X.com)')
    p_tok.add_argument('--client-key', default='')
    p_tok.add_argument('--client-secret', default='')
    p_tok.add_argument('--api-key', default='', help='OAuth 1.0a API Key / Consumer Key (para X.com)')
    p_tok.add_argument('--api-secret', default='', help='OAuth 1.0a API Key Secret / Consumer Secret (para X.com)')
    p_tok.add_argument('--username', default='', help='Handle da conta (ex.: umfuturoproximo)')
    p_tok.set_defaults(func=cmd_set_token)

    # auth
    p_auth = sub.add_parser('auth', help='Executa fluxo OAuth2 no navegador para Instagram, TikTok, YouTube ou X.com')
    p_auth.add_argument('--platform', choices=['instagram', 'tiktok', 'youtube', 'x'], required=True)
    p_auth.add_argument('--client-id', default='')
    p_auth.add_argument('--client-key', default='')
    p_auth.add_argument('--client-secret', default='')
    p_auth.add_argument('--app-id', default='')
    p_auth.add_argument('--app-secret', default='')
    p_auth.add_argument('--redirect-uri', default='')
    p_auth.add_argument('--code', default=None)
    p_auth.set_defaults(func=cmd_auth)

    # sync-site
    p_sync = sub.add_parser('sync-site', help='Sincroniza social_history.json com os artigos do site no Supabase')
    p_sync.add_argument('--config', default=None)
    p_sync.set_defaults(func=cmd_sync_site)

    # sync-queue (atualiza fila de curadoria no Supabase sem publicar)
    p_sync_q = sub.add_parser(
        'sync-queue',
        help='Atualiza a fila de curadoria social (/futuroadmin/social) com novos artigos e Reels do Instagram/Muse',
    )
    p_sync_q.add_argument('--limit-articles', type=int, default=45)
    p_sync_q.add_argument('--limit-ig', type=int, default=25)
    p_sync_q.add_argument('--no-instagram', action='store_true', help='Não consultar a API do Instagram neste sync')
    p_sync_q.add_argument('--config', default=None)
    p_sync_q.set_defaults(func=cmd_sync_queue)

    # sync-instagram (cross-post automático de vídeos externos/Muse do Instagram -> TikTok e YouTube Shorts)
    p_ig_sync = sub.add_parser(
        'sync-instagram',
        help='Detecta vídeos externos (Muse) publicados no Instagram e sobe automaticamente no TikTok e YouTube Shorts',
    )
    p_ig_sync.add_argument('--platforms', default='tiktok,youtube', help='Redes destino: tiktok,youtube (padrão) ou apenas uma')
    p_ig_sync.add_argument('--max', type=int, default=5, help='Máximo de vídeos externos para processar por execução (padrão: 5)')
    p_ig_sync.add_argument('--scan-limit', type=int, default=25, help='Quantos Reels recentes inspecionar no Instagram (padrão: 25)')
    p_ig_sync.add_argument('--tiktok-mode', choices=['auto', 'direct', 'inbox'], default='auto')
    p_ig_sync.add_argument('--yt-privacy', choices=['public', 'unlisted', 'private'], default=None)
    p_ig_sync.add_argument('--yt-no-comment', action='store_true', help='Não postar 1º comentário automático no YouTube')
    p_ig_sync.add_argument('--yt-now', action='store_true', help='Publica imediatamente no YouTube em vez de agendar no próximo horário fixo')
    p_ig_sync.add_argument('--url', default=None, help='Filtrar por uma URL específica do Instagram (ex.: https://www.instagram.com/p/Dhazn-evSL4/)')
    p_ig_sync.add_argument('--dry-run', action='store_true', help='Apenas detecta e lista os pendentes sem baixar nem publicar')
    p_ig_sync.add_argument('--force', action='store_true', help='Reprocessa mesmo se já marcado no histórico')
    p_ig_sync.add_argument('--from-queue', action='store_true', help='Publica apenas vídeos Muse aprovados na fila (/futuroadmin/social)')
    p_ig_sync.add_argument('--config', default=None)
    p_ig_sync.set_defaults(func=cmd_sync_instagram)

    # optimize-youtube (otimiza retroativamente Shorts já publicados)
    p_opt_yt = sub.add_parser(
        'optimize-youtube',
        help='Otimiza títulos (<=55c sem #Shorts), descrições, flag de IA e capas dos Shorts já publicados no YouTube',
    )
    p_opt_yt.add_argument('--dry-run', action='store_true', help='Apenas simula e mostra os novos títulos sem alterar no YouTube')
    p_opt_yt.add_argument('--no-thumbnails', action='store_true', help='Não tentar enviar miniaturas customizadas via API')
    p_opt_yt.add_argument('--config', default=None)
    p_opt_yt.set_defaults(func=cmd_optimize_youtube)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
