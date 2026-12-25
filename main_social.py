#!/usr/bin/env python3
"""
CLI de Automação de Redes Sociais (@umfuturoproximonews — Instagram & TikTok)
Portal Um Futuro Próximo (https://umfuturoproximo.com.br)

Exemplos de uso:
  python main_social.py status
  python main_social.py generate --max 2
  python main_social.py generate --slug robo-humanoide-... --mode clip --video-url "https://youtube.com/watch?v=..."
  python main_social.py flow-pack --max 3
  python main_social.py set-token --platform instagram --token "IGA..."
  python main_social.py auth --platform tiktok --client-key "..." --client-secret "..."
  python main_social.py run --max 2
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
from src.social.media_builder import resolve_article_image
from src.social.oauth_helper import (
    load_social_tokens,
    run_instagram_oauth_flow,
    run_tiktok_oauth_flow,
    update_platform_tokens,
)
from src.social.pipeline_social import (
    build_social_assets_for_article,
    fetch_supabase_articles,
    run_social_pipeline,
    sync_social_history_to_supabase,
)
from src.social.script_generator import SocialScriptGenerator
from src.social.tiktok_publisher import TikTokPublisher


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
    print(f"✅ PACOTES GERADOS: {summary['processed']} | ERROS: {summary['errors']}")
    for item in summary['items']:
        print(f"   • [{item.get('mode_used', 'erro')}] {item['title']}")
        if item.get('reel_mp4'):
            print(f"     🎥 Vídeo 9:16: {item['reel_mp4']}")
        if item.get('error'):
            print(f"     ❌ Erro: {item['error']}")
    print("=" * 64 + "\n")
    return 0 if summary['errors'] == 0 else 1


def cmd_run(args):
    settings = load_settings(args.config)
    setup_logging(settings)

    summary = run_social_pipeline(
        settings_path=args.config,
        slug=args.slug,
        max_items=args.max,
        mode=args.mode,
        platforms=args.platforms,
        ig_format=args.ig_format,
        tiktok_mode=args.tiktok_mode,
        video_override=args.video_url or args.video_file or '',
        voice=args.voice or '',
        tts_provider=args.tts_provider or '',
        voicebox_profile=args.voice_profile or '',
        voicebox_model_size=args.voice_model or '',
        voicebox_speed=args.voice_speed,
        include_drafts=args.include_drafts,
        dry_run=args.dry_run,
        force=args.force,
    )

    print("\n" + "=" * 64)
    print("📊 RESUMO DA PUBLICAÇÃO SOCIAL (@umfuturoproximonews)")
    print("=" * 64)
    print(f"   Matérias processadas:    {summary['processed']}")
    print(f"   Publicadas no Instagram: {summary['published_instagram']}")
    print(f"   Enviadas ao TikTok:      {summary['published_tiktok']}")
    print(f"   Erros:                   {summary['errors']}")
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


def main():
    parser = argparse.ArgumentParser(
        description='Automação de Vídeos Curtos & Posts para @umfuturoproximonews (Instagram e TikTok)'
    )
    sub = parser.add_subparsers(dest='command')

    # status
    p_status = sub.add_parser('status', help='Verifica status das APIs (Meta, TikTok), FFmpeg, Edge-TTS e Ollama')
    p_status.add_argument('--config', default=None)
    p_status.set_defaults(func=cmd_status)

    # generate (preview local)
    p_gen = sub.add_parser('generate', help='Gera vídeos 9:16, carrossel 4:5 e legendas localmente sem publicar')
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
    p_run = sub.add_parser('run', help='Gera os ativos e publica via API no Instagram e TikTok')
    p_run.add_argument('--slug', default=None)
    p_run.add_argument('--max', type=int, default=2)
    p_run.add_argument('--mode', choices=['auto', 'clip', 'reel', 'flow'], default='auto')
    p_run.add_argument('--platforms', choices=['all', 'instagram', 'tiktok'], default='all')
    p_run.add_argument('--ig-format', choices=['reel', 'carousel', 'both'], default='reel')
    p_run.add_argument('--tiktok-mode', choices=['auto', 'direct', 'inbox'], default='auto')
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
    p_tok.add_argument('--platform', choices=['instagram', 'tiktok'], required=True)
    p_tok.add_argument('--token', default='')
    p_tok.add_argument('--refresh-token', default='')
    p_tok.add_argument('--ig-user-id', default='')
    p_tok.add_argument('--app-id', default='')
    p_tok.add_argument('--app-secret', default='')
    p_tok.add_argument('--client-key', default='')
    p_tok.add_argument('--client-secret', default='')
    p_tok.set_defaults(func=cmd_set_token)

    # auth
    p_auth = sub.add_parser('auth', help='Executa fluxo OAuth2 no navegador para Instagram ou TikTok')
    p_auth.add_argument('--platform', choices=['instagram', 'tiktok'], required=True)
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

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
