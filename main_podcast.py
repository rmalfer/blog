#!/usr/bin/env python3
"""
CLI de Podcast (Apple Podcasts & Spotify) + Narração de Artigos ('Ouvir esta Matéria') + Cloudflare R2
Portal Um Futuro Próximo (https://umfuturoproximo.com.br)

Exemplos de uso:
  python main_podcast.py status
  python main_podcast.py preselect
  python main_podcast.py upload-covers
  python main_podcast.py generate-trailer
  python main_podcast.py generate-radar --max-articles 3
  python main_podcast.py generate-deepdive --slug como-rodar-llms-locais-ollama-windows-linux-guia-completo
  python main_podcast.py narrate-articles --max 2
  python main_podcast.py narrate-articles --slug como-rodar-llms-locais-ollama-windows-linux-guia-completo
  python main_podcast.py set-r2 --access-key "..." --secret-key "..."
"""

import argparse
from datetime import datetime, timezone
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
from src.podcast.audio_producer import (
    build_article_narration_script,
    build_radar_roundup_script,
    build_trailer_script,
    synthesize_and_master_script,
)
from src.podcast.r2_uploader import CloudflareR2Uploader, load_r2_credentials, save_r2_credentials
from src.podcast.store import PodcastStore, preselect_articles_for_podcast, strip_html_plain

BASE_DIR = Path(__file__).resolve().parent
COVERS_DIR = BASE_DIR / 'public' / 'images' / 'podcast'
OUTPUT_DIR = BASE_DIR / 'data' / 'podcast' / 'output'


def cmd_status(args):
    settings = load_settings(args.config)
    creds = load_r2_credentials()
    uploader = CloudflareR2Uploader(creds)
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    articles = store.fetch_published_articles(limit=100)
    with_audio = sum(1 for a in articles if a.get('audio_meta'))

    print("\n" + "=" * 70)
    print("🎙️ STATUS DO PODCAST & AUDIOBOOKS (CLOUDFLARE R2) — UM FUTURO PRÓXIMO")
    print("=" * 70)
    print(f"• Bucket Cloudflare R2:   {uploader.bucket_name} ({'✅ Credenciais prontas' if uploader.is_configured() else '⚠️ Sem chave de escrita local'})")
    print(f"• Domínio Público R2:     {uploader.public_base_url}")
    print(f"• Feed Apple / Spotify:   {store.site_url}/podcast/feed.xml")
    print(f"• Feed RSS de Notícias:   {store.site_url}/feed.xml")
    print(f"• Episódios publicados:   {len(state.get('episodes') or [])}")
    print(f"• Artigos com narração:   {with_audio}/{len(articles)} publicados com player 'Ouvir esta Matéria'")
    print("=" * 70 + "\n")
    return 0


def cmd_set_r2(args):
    updates = {}
    if args.account_id:
        updates['account_id'] = args.account_id.strip()
    if args.bucket:
        updates['bucket_name'] = args.bucket.strip()
    if args.public_url:
        updates['public_base_url'] = args.public_url.strip().rstrip('/')
    if args.access_key:
        updates['access_key_id'] = args.access_key.strip()
    if args.secret_key:
        updates['secret_access_key'] = args.secret_key.strip()
    if args.session_token is not None:
        updates['session_token'] = args.session_token.strip()
    if args.cf_token:
        updates['cf_api_token'] = args.cf_token.strip()

    saved_path = save_r2_credentials(updates)
    print(f"\n✅ Credenciais do Cloudflare R2 salvas em: {saved_path}\n")
    return 0


def cmd_preselect(args):
    settings = load_settings(args.config)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    articles = store.fetch_published_articles(limit=100)
    plan = preselect_articles_for_podcast(articles, state, radar_size=args.radar_size)

    print("\n" + "=" * 72)
    print("🧭 PRÉ-SELEÇÃO AUTOMÁTICA DE PAUTAS — PODCAST & AUDIOBOOKS")
    print("=" * 72)
    print(f"Matérias publicadas: {len(articles)} | Já no Podcast: {plan['covered_count']} | Disponíveis: {plan['uncovered_count']}")

    print("\n1️⃣ PRÓXIMO EPISÓDIO 'RADAR UM FUTURO PRÓXIMO' (Giro 3 Dias — Mix de Editorias):")
    for i, a in enumerate(plan['next_radar_batch'], 1):
        print(f"   {i}. [{a['category_name']}] ({a['word_count']}w) {a['title']}")
        print(f"      slug: {a['slug']}")

    print("\n2️⃣ CANDIDATAS A 'DOSSIÊ TÉCNICO / DEEP DIVE' (Episódio Individual Perene):")
    for i, a in enumerate(plan['deep_dive_candidates'][:5], 1):
        print(f"   {i}. [Score {a['podcast_score']}] ({a['word_count']}w) {a['title']}")
        print(f"      slug: {a['slug']}")

    print(f"\n3️⃣ ARTIGOS PENDENTES DO PLAYER 'OUVIR ESTA MATÉRIA': {len(plan['pending_article_audiobooks'])} artigos")
    for i, a in enumerate(plan['pending_article_audiobooks'][:5], 1):
        print(f"   {i}. {a['slug']} ({a['word_count']}w)")
    print("=" * 72 + "\n")
    return 0


def cmd_upload_covers(args):
    uploader = CloudflareR2Uploader()
    mapping = [
        ('show-cover-3000.jpg', 'podcast/covers/show-cover-3000.jpg'),
        ('show-deepdive-3000.jpg', 'podcast/covers/show-deepdive-3000.jpg'),
        ('apple-channel-bg-4320x1080.jpg', 'podcast/covers/apple-channel-bg-4320x1080.jpg'),
        ('apple-channel-logo-3000x750.png', 'podcast/covers/apple-channel-logo-3000x750.png'),
        ('apple-channel-icon-3000.jpg', 'podcast/covers/apple-channel-icon-3000.jpg'),
    ]
    print("\n☁️ ENVIANDO CAPAS 3000x3000 E KIT APPLE CHANNEL PARA O CLOUDFLARE R2...\n")
    for fname, r2_key in mapping:
        fpath = COVERS_DIR / fname
        if not fpath.exists():
            print(f"   ⚠️ Arquivo ausente: {fpath}")
            continue
        res = uploader.upload_file(fpath, r2_key, cache_control='public, max-age=3600')
        print(f"   ✅ {fname:<34} -> {res['url']} ({res['bytes'] // 1024} KB)")
    print()
    return 0


def cmd_generate_trailer(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()

    script = build_trailer_script()
    slug = 'ep-000-trailer-um-futuro-proximo'
    local_mp3 = OUTPUT_DIR / f'{slug}.mp3'
    title = 'Trailer — Bem-vindo ao Podcast Um Futuro Próximo'

    print(f"\n🎙️ Gerando {title} na voz clonada '{settings.get('social', {}).get('voicebox_profile', 'Minha Voz')}'...")
    audio_info = synthesize_and_master_script(
        script_text=script,
        output_mp3=local_mp3,
        title=title,
        social_cfg=settings.get('social') or {},
        bitrate='128k',
        speed=1.00,
    )

    ver_tag = datetime.now(timezone.utc).strftime('v%Y%m%d%H%M')
    up = uploader.upload_file(local_mp3, f'podcast/episodes/{slug}-{ver_tag}.mp3')
    now_iso = datetime.now(timezone.utc).isoformat()
    episode = {
        'id': 'ufp-podcast-trailer-000',
        'guid': 'ufp-podcast-trailer-000',
        'slug': slug,
        'show_slug': 'principal',
        'title': title,
        'summary': (
            'Conheça a proposta editorial do podcast Um Futuro Próximo: giros técnicos e dossiês '
            'aprofundados sobre Inteligência Artificial, Robôs Humanoides, Biotecnologia e Deep Tech '
            'com apresentação de Riccardo Malfer.'
        ),
        'show_notes_html': (
            '<p>Bem-vindo ao podcast oficial do portal <strong>Um Futuro Próximo</strong>, apresentado por '
            '<strong>Riccardo Malfer</strong>.</p>'
            '<p>Acompanhe análises sem hype sobre Inteligência Artificial em produção, LLMs locais, '
            'Robôs Humanoides, Biotecnologia e Tecnologias Emergentes.</p>'
            f'<p>Leia todas as reportagens em <a href="{store.site_url}">{store.site_url}</a>.</p>'
        ),
        'script_text': script,
        'audio_url': up['url'],
        'audio_bytes': up['bytes'],
        'duration_sec': audio_info['duration_sec'],
        'cover_url': f'{uploader.public_base_url}/podcast/covers/show-cover-3000.jpg',
        'episode_type': 'trailer',
        'format_kind': 'trailer',
        'season_number': 1,
        'episode_number': None,
        'article_slugs': [],
        'link_url': f'{store.site_url}/podcast',
        'explicit': False,
        'status': 'published',
        'published_at': now_iso,
        'created_at': now_iso,
    }
    store.upsert_episode(state, episode, sync_cloud=True)
    print(f"   ✅ Trailer publicado! URL R2: {up['url']} ({audio_info['duration_sec']}s | {up['bytes'] // 1024} KB)\n")
    return 0


def cmd_generate_radar(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    articles = store.fetch_published_articles(limit=100)

    existing_ep = None
    if getattr(args, 'replace_ep', None):
        existing_ep = next(
            (e for e in (state.get('episodes') or []) if e.get('episode_number') == args.replace_ep),
            None,
        )

    if args.slugs:
        wanted = [s.strip() for s in args.slugs.split(',') if s.strip()]
        batch = [a for s in wanted for a in articles if a['slug'] == s]
    elif existing_ep and existing_ep.get('article_slugs'):
        wanted = existing_ep['article_slugs']
        batch = [a for s in wanted for a in articles if a['slug'] == s]
    else:
        plan = preselect_articles_for_podcast(articles, state, radar_size=args.max_articles)
        batch = plan['next_radar_batch']

    if not batch:
        print("\n⚠️ Nenhuma matéria inédita disponível para montar novo episódio Radar.\n")
        return 0

    ep_num = int(args.replace_ep) if getattr(args, 'replace_ep', None) else store.next_episode_number(state, 'principal')
    print(f"\n🧠 Roteirizando Radar #{ep_num:02d} com {len(batch)} matérias via Ollama...")
    pack = build_radar_roundup_script(
        articles=batch,
        episode_number=ep_num,
        ollama_cfg=settings.get('ollama') or {},
    )

    slug = existing_ep['slug'] if existing_ep else f"ep-{ep_num:03d}-radar-{batch[0]['slug'][:42]}".rstrip('-')
    local_mp3 = OUTPUT_DIR / f'{slug}.mp3'

    print(f"🎙️ Sintetizando voz clonada 1.7B para '{pack['title']}' ({len(pack['script'].split())} palavras)...")
    audio_info = synthesize_and_master_script(
        script_text=pack['script'],
        output_mp3=local_mp3,
        title=pack['title'],
        social_cfg=settings.get('social') or {},
        bitrate='128k',
        speed=1.00,
    )

    ver_tag = datetime.now(timezone.utc).strftime('v%Y%m%d%H%M')
    up = uploader.upload_file(local_mp3, f'podcast/episodes/{slug}-{ver_tag}.mp3')
    now_iso = datetime.now(timezone.utc).isoformat()
    episode = {
        'id': existing_ep['id'] if existing_ep else f'ufp-podcast-ep-{ep_num:03d}',
        'guid': existing_ep['guid'] if existing_ep else f'ufp-podcast-ep-{ep_num:03d}',
        'slug': slug,
        'show_slug': 'principal',
        'title': pack['title'],
        'summary': pack['summary'],
        'show_notes_html': pack['show_notes_html'],
        'script_text': pack['script'],
        'audio_url': up['url'],
        'audio_bytes': up['bytes'],
        'duration_sec': audio_info['duration_sec'],
        'cover_url': f'{uploader.public_base_url}/podcast/covers/show-cover-3000.jpg',
        'episode_type': 'full',
        'format_kind': 'radar_roundup',
        'season_number': 1,
        'episode_number': ep_num,
        'article_slugs': [a['slug'] for a in batch],
        'link_url': f'{store.site_url}/podcast#{slug}',
        'explicit': False,
        'status': 'published',
        'published_at': now_iso,
        'created_at': now_iso,
    }
    store.upsert_episode(state, episode, sync_cloud=True)
    print(f"   ✅ Episódio Radar #{ep_num:02d} publicado! {up['url']} ({audio_info['duration_sec']}s | {up['bytes'] // 1024} KB)\n")
    return 0


def cmd_generate_deepdive(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    articles = store.fetch_published_articles(limit=100)

    target = None
    if args.slug:
        target = next((a for a in articles if a['slug'] == args.slug.strip()), None)
    else:
        plan = preselect_articles_for_podcast(articles, state)
        target = (plan['deep_dive_candidates'] or plan['next_radar_batch'] or [None])[0]

    if not target:
        print("\n⚠️ Artigo não encontrado para Dossiê Deep Dive.\n")
        return 1

    ep_num = store.next_episode_number(state, 'principal')
    ep_title = f"Dossiê #{ep_num:02d}: {target['title']}"
    if len(ep_title) > 140:
        ep_title = ep_title[:137].rstrip() + "..."

    print(f"\n🧠 Adaptando Dossiê Técnico '{target['title']}' para áudio falado...")
    script = build_article_narration_script(
        article=target,
        ollama_cfg=settings.get('ollama') or {},
        mode='deep_dive',
    )

    slug = f"ep-{ep_num:03d}-dossie-{target['slug'][:45]}".rstrip('-')
    local_mp3 = OUTPUT_DIR / f'{slug}.mp3'
    print(f"🎙️ Sintetizando voz clonada ({len(script.split())} palavras)...")
    audio_info = synthesize_and_master_script(
        script_text=script,
        output_mp3=local_mp3,
        title=ep_title,
        social_cfg=settings.get('social') or {},
        bitrate='128k',
        speed=1.00,
    )

    ver_tag = datetime.now(timezone.utc).strftime('v%Y%m%d%H%M')
    up = uploader.upload_file(local_mp3, f'podcast/episodes/{slug}-{ver_tag}.mp3')
    now_iso = datetime.now(timezone.utc).isoformat()
    art_url = f"{store.site_url}/noticia/{target['slug']}"
    summary = strip_html_plain(target.get('excerpt') or target.get('plain_text', '')[:320])

    episode = {
        'id': f'ufp-podcast-ep-{ep_num:03d}',
        'guid': f'ufp-podcast-ep-{ep_num:03d}',
        'slug': slug,
        'show_slug': args.show,
        'title': ep_title,
        'summary': summary,
        'show_notes_html': (
            f"<p>{summary}</p>"
            f"<p><strong>Leia o guia técnico completo com diagramas e referências:</strong> "
            f"<a href=\"{art_url}\">{target['title']}</a></p>"
        ),
        'script_text': script,
        'audio_url': up['url'],
        'audio_bytes': up['bytes'],
        'duration_sec': audio_info['duration_sec'],
        'cover_url': f"{uploader.public_base_url}/podcast/covers/{'show-deepdive-3000.jpg' if args.show == 'dossies' else 'show-cover-3000.jpg'}",
        'episode_type': 'full',
        'format_kind': 'deep_dive',
        'season_number': 1,
        'episode_number': ep_num,
        'article_slugs': [target['slug']],
        'link_url': art_url,
        'explicit': False,
        'status': 'published',
        'published_at': now_iso,
        'created_at': now_iso,
    }
    store.upsert_episode(state, episode, sync_cloud=True)
    print(f"   ✅ Dossiê #{ep_num:02d} publicado! {up['url']} ({audio_info['duration_sec']}s | {up['bytes'] // 1024} KB)\n")
    return 0


def cmd_narrate_articles(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    articles = store.fetch_published_articles(limit=100)

    if args.slug:
        targets = [a for a in articles if a['slug'] == args.slug.strip()]
    else:
        targets = [a for a in articles if args.force or not a.get('audio_meta')][: args.max]

    if not targets:
        print("\n✅ Todos os artigos selecionados já possuem áudio narrado no Cloudflare R2!\n")
        return 0

    for idx, art in enumerate(targets, 1):
        print(f"\n[{idx}/{len(targets)}] 🎧 Gerando áudio da matéria: {art['title']}")
        script = build_article_narration_script(
            article=art,
            ollama_cfg=settings.get('ollama') or {},
            mode='audiobook',
        )
        local_mp3 = OUTPUT_DIR / 'articles' / f"{art['slug']}.mp3"
        audio_info = synthesize_and_master_script(
            script_text=script,
            output_mp3=local_mp3,
            title=art['title'],
            social_cfg=settings.get('social') or {},
            bitrate='96k',
            speed=1.00,
        )
        ver_tag = datetime.now(timezone.utc).strftime('v%Y%m%d%H%M')
        up = uploader.upload_file(local_mp3, f"articles/audio/{art['slug']}-{ver_tag}.mp3")
        meta = {
            'url': up['url'],
            'duration_sec': audio_info['duration_sec'],
            'bytes': up['bytes'],
            'voice': 'Riccardo Malfer',
            'generated_at': datetime.now(timezone.utc).isoformat(),
        }
        store.attach_audio_to_article(
            article_id=art['id'],
            raw_content=art['content'],
            audio_meta=meta,
        )
        print(f"   ✅ Áudio vinculado ao artigo! {up['url']} ({audio_info['duration_sec']}s | {up['bytes'] // 1024} KB)")

    print()
    return 0


def cmd_set_links(args):
    settings = load_settings(args.config)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    for show_key in ('principal', 'dossies'):
        if show_key in state.get('shows', {}):
            if args.apple is not None:
                state['shows'][show_key]['apple_podcasts_url'] = args.apple.strip() or None
            if args.spotify is not None:
                state['shows'][show_key]['spotify_url'] = args.spotify.strip() or None
    store.save_state(state, sync_cloud=True)
    print("\n✅ Links oficiais atualizados e sincronizados com Supabase!")
    print(f"   Apple Podcasts: {state['shows']['principal'].get('apple_podcasts_url')}")
    print(f"   Spotify:        {state['shows']['principal'].get('spotify_url')}\n")
    return 0


def cmd_auto_run(args):
    """
    Rotina automática inteligente (pode rodar todo dia no run_daily.bat):
    - Só gera novo episódio Radar se já se passaram >= min_days desde o último Radar
      E houver pelo menos min_radar matérias inéditas.
    - Narra até max_narrate artigos publicados pendentes para o player 'Ouvir esta Matéria'.
    """
    settings = load_settings(args.config)
    setup_logging(settings)
    uploader = CloudflareR2Uploader()
    store = PodcastStore(settings, r2_public_url=uploader.public_base_url)
    state = store.load_state()
    articles = store.fetch_published_articles(limit=100)
    plan = preselect_articles_for_podcast(articles, state, radar_size=args.min_radar)

    print("\n" + "=" * 70)
    print("🤖 CICLO AUTOMÁTICO DE PODCAST & AUDIOBOOKS — UM FUTURO PRÓXIMO")
    print("=" * 70)

    # Verifica intervalo mínimo em dias desde o último episódio Radar publicado
    min_days = int(getattr(args, 'min_days', 3) or 0)
    days_since_last_radar = None
    radar_eps = [
        e for e in (state.get('episodes') or [])
        if e.get('status') == 'published' and e.get('format_kind') == 'radar_roundup' and e.get('published_at')
    ]
    if radar_eps:
        try:
            last_pub_raw = str(radar_eps[0]['published_at']).replace('Z', '+00:00')
            last_dt = datetime.fromisoformat(last_pub_raw)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            days_since_last_radar = (datetime.now(timezone.utc) - last_dt).total_seconds() / 86400.0
        except Exception:
            days_since_last_radar = None

    date_ok = (days_since_last_radar is None) or (days_since_last_radar >= (min_days - 0.15))

    if not date_ok:
        remaining = max(0.1, min_days - (days_since_last_radar or 0.0))
        print(
            f"📅 Radar em dia: último episódio foi há {days_since_last_radar:.1f} dia(s) "
            f"(próximo previsto em ~{remaining:.1f} dia(s), ciclo de {min_days} dias)."
        )
    elif len(plan['next_radar_batch']) >= args.min_radar:
        radar_args = argparse.Namespace(
            config=args.config,
            max_articles=args.min_radar,
            slugs='',
            replace_ep=None,
        )
        cmd_generate_radar(radar_args)
    else:
        print(
            f"ℹ️ Radar adiado: apenas {len(plan['next_radar_batch'])} matéria(s) inédita(s) "
            f"(mínimo configurado: {args.min_radar})."
        )

    if args.max_narrate > 0:
        nar_args = argparse.Namespace(
            config=args.config,
            slug='',
            max=args.max_narrate,
            force=False,
        )
        cmd_narrate_articles(nar_args)

    print("✅ Ciclo automático finalizado!\n")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description='Motor de Podcast (Apple/Spotify) & Narração de Artigos (Cloudflare R2) — Um Futuro Próximo'
    )
    sub = parser.add_subparsers(dest='command')

    p_st = sub.add_parser('status', help='Exibe status do R2, feeds, episódios e artigos com áudio')
    p_st.add_argument('--config', default=None)
    p_st.set_defaults(func=cmd_status)

    p_r2 = sub.add_parser('set-r2', help='Salva credenciais do Cloudflare R2 localmente em data/r2_credentials.json')
    p_r2.add_argument('--account-id', default=None)
    p_r2.add_argument('--bucket', default=None)
    p_r2.add_argument('--public-url', default=None)
    p_r2.add_argument('--access-key', default=None)
    p_r2.add_argument('--secret-key', default=None)
    p_r2.add_argument('--session-token', default=None)
    p_r2.add_argument('--cf-token', default=None)
    p_r2.set_defaults(func=cmd_set_r2)

    p_pre = sub.add_parser('preselect', help='Exibe matérias pré-selecionadas para Radar 3 Dias, Dossiês e Audiobooks')
    p_pre.add_argument('--radar-size', type=int, default=3)
    p_pre.add_argument('--config', default=None)
    p_pre.set_defaults(func=cmd_preselect)

    p_cov = sub.add_parser('upload-covers', help='Envia capas 3000x3000 e assets do Apple Channel para o Cloudflare R2')
    p_cov.add_argument('--config', default=None)
    p_cov.set_defaults(func=cmd_upload_covers)

    p_tr = sub.add_parser('generate-trailer', help='Gera e publica o Trailer Oficial (#00) no R2 e no Feed do Podcast')
    p_tr.add_argument('--config', default=None)
    p_tr.set_defaults(func=cmd_generate_trailer)

    p_rad = sub.add_parser('generate-radar', help='Gera e publica episódio Radar (giro de 3-4 notícias) no R2 + Feed')
    p_rad.add_argument('--max-articles', type=int, default=3)
    p_rad.add_argument('--slugs', default='', help='Slugs específicos separados por vírgula (opcional)')
    p_rad.add_argument('--replace-ep', type=int, default=None, help='Substitui no mesmo GUID o episódio Radar de número N')
    p_rad.add_argument('--config', default=None)
    p_rad.set_defaults(func=cmd_generate_radar)

    p_dd = sub.add_parser('generate-deepdive', help='Gera e publica episódio Dossiê Técnico individual no R2 + Feed')
    p_dd.add_argument('--slug', default='', help='Slug do artigo (se omitido, usa o melhor candidato pré-selecionado)')
    p_dd.add_argument('--show', choices=['principal', 'dossies'], default='principal')
    p_dd.add_argument('--config', default=None)
    p_dd.set_defaults(func=cmd_generate_deepdive)

    p_nar = sub.add_parser('narrate-articles', help="Gera áudio 'Ouvir esta Matéria' em artigos publicados e sobe no R2")
    p_nar.add_argument('--slug', default='', help='Slug de um artigo específico')
    p_nar.add_argument('--max', type=int, default=2, help='Quantidade máxima de artigos por execução')
    p_nar.add_argument('--force', action='store_true', help='Regera mesmo se o artigo já tiver áudio')
    p_nar.add_argument('--config', default=None)
    p_nar.set_defaults(func=cmd_narrate_articles)

    p_lnk = sub.add_parser('set-links', help='Atualiza os links oficiais do Apple Podcasts e Spotify no Supabase')
    p_lnk.add_argument('--apple', default=None, help='URL do Canal ou Show no Apple Podcasts')
    p_lnk.add_argument('--spotify', default=None, help='URL do Show no Spotify')
    p_lnk.add_argument('--config', default=None)
    p_lnk.set_defaults(func=cmd_set_links)

    p_auto = sub.add_parser('auto-run', help='Ciclo automático inteligente (Radar a cada N dias se >= 3 pautas + narração de artigos)')
    p_auto.add_argument('--min-radar', type=int, default=3)
    p_auto.add_argument('--min-days', type=int, default=3, help='Intervalo mínimo em dias entre episódios Radar')
    p_auto.add_argument('--max-narrate', type=int, default=2)
    p_auto.add_argument('--config', default=None)
    p_auto.set_defaults(func=cmd_auto_run)

    args = parser.parse_args()
    if not args.command:
        args.command = 'status'
        args.config = None
        return cmd_status(args)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
