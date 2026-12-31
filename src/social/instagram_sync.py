"""
Sincronização e Cross-Posting Automático de Vídeos Externos (Meta Muse) do Instagram
para TikTok, YouTube Shorts e fila manual do X.com.

Fluxo:
1. Consulta os Reels/Vídeos recentes de @umfuturoproximonews via Instagram Graph API v22.0
   (incluindo `media_url` direto do MP4).
2. Identifica quais vídeos NÃO pertencem às matérias do portal (origem `externo_muse`):
   - Ignora Reels já vinculados a artigos do portal em `social_history.json` ou legendas com `/noticia/<slug>`.
   - Reconhece Reels externos já sincronizados anteriormente (por `instagram_media_id` ou `instagram_url`)
     para nunca duplicar envios, completando apenas plataformas que ainda faltam (ex.: TikTok ou YouTube).
3. Para cada vídeo externo pendente:
   - Baixa o MP4 direto da `media_url` da Meta para `data/social/output/<muse-slug>/muse_reel.mp4`.
   - Gera título limpo (<=100 chars para Shorts), descrição otimizada com créditos/CTA do portal,
     hashtags, legenda para TikTok, 1º comentário para YouTube Shorts e rascunho em `POSTS_X_MANUAL.md`.
   - Publica automaticamente no TikTok (Direct/Inbox) e YouTube Shorts (público + 1º comentário).
   - Salva o registro em `data/social/social_history.json` com `source_origin: "externo_muse"`
     para rastreamento unificado no painel de Inteligência & Audiência.
"""

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import requests

from ..pipeline_supabase import load_settings
from ..supabase_publisher import slugify
from .oauth_helper import load_social_tokens, update_platform_tokens
from .pipeline_social import (
    OUTPUT_DIR,
    export_x_manual_pack,
    fetch_supabase_articles,
    load_social_history,
    save_social_history,
)
from .script_generator import SocialScriptGenerator
from .tiktok_publisher import TikTokPublisher
from .youtube_publisher import YouTubePublisher, compute_next_schedule_slot

logger = logging.getLogger(__name__)

HASHTAG_RE = re.compile(r'#[\wÀ-ÿ]+', re.UNICODE)
URL_RE = re.compile(r'https?://\S+', re.I)


def _normalize_ig_url(url: str) -> str:
    """Normaliza URLs /p/CODE/ e /reel/CODE/ para comparar independentemente do prefixo."""
    u = (url or '').strip().rstrip('/')
    m = re.search(r'instagram\.com/(?:p|reel|tv)/([^/?#]+)', u, re.I)
    if m:
        return m.group(1)
    return u.lower()


def _extract_caption_parts(caption: str) -> Dict[str, Any]:
    """Extrai título principal (1ª linha), corpo limpo e hashtags da legenda do Instagram."""
    raw = (caption or '').strip()
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    first_line = lines[0] if lines else 'Vídeo Um Futuro Próximo'

    # Remove hashtags da linha de título caso estejam coladas no título
    title_clean = HASHTAG_RE.sub('', first_line).strip(' -—:|•')
    if not title_clean:
        title_clean = 'Novidade em IA e Tecnologia'

    # Coleta hashtags originais (sem duplicar)
    seen_tags: List[str] = []
    for tag in HASHTAG_RE.findall(raw):
        clean_t = tag.lstrip('#').strip()
        if clean_t and clean_t.lower() not in [t.lower() for t in seen_tags]:
            seen_tags.append(clean_t)

    # Corpo sem bloco final puramente de hashtags
    body_lines: List[str] = []
    for ln in lines[1:]:
        without_tags = HASHTAG_RE.sub('', ln).strip()
        if without_tags:
            body_lines.append(ln)
    body_text = '\n\n'.join(body_lines).strip()

    return {
        'raw': raw,
        'title': title_clean,
        'body': body_text,
        'hashtags': seen_tags,
    }


def _build_muse_slug(title: str, shortcode: str) -> str:
    """Gera um slug estável e legível começando com `muse-`."""
    base = slugify(title or '')[:48].strip('-')
    if not base:
        base = shortcode.lower() if shortcode else 'video'
    return f"muse-{base}"


def _build_crosspost_copy(
    caption: str,
    ig_permalink: str,
    site_url: str = 'https://umfuturoproximo.com.br',
    x_handle: str = '@umfuturoproximo',
) -> Dict[str, Any]:
    """Monta os textos adaptados para YouTube Shorts, TikTok e X.com a partir da legenda do Instagram."""
    parts = _extract_caption_parts(caption)
    title = parts['title']
    body = parts['body']
    hashtags = parts['hashtags']

    links_url = f"{site_url.rstrip('/')}/links"

    # Título YouTube Shorts (<= 55 chars, sem #Shorts, com 1 palavra-chave em MAIÚSCULAS)
    yt_title = SocialScriptGenerator._build_youtube_shorts_title(title, title, title)

    # Tags YouTube
    default_tags = ['Inteligência Artificial', 'Robótica', 'Tecnologia', 'Um Futuro Próximo']
    yt_tags: List[str] = []
    for t in hashtags + default_tags:
        if t and t.lower() not in [x.lower() for x in yt_tags]:
            yt_tags.append(t)

    # Descrição YouTube Shorts (SEO enxuto com no máximo 3 hashtags)
    tag_line = ' '.join(f"#{t}" for t in yt_tags[:3])
    yt_desc_blocks = [title]
    if body:
        yt_desc_blocks.append(body)
    yt_desc_blocks.append(
        f"🌐 Portal completo: {site_url}\n"
        f"✍️ Riccardo Malfer | Um Futuro Próximo"
    )
    yt_desc_blocks.append(tag_line)
    yt_description = '\n\n'.join(b for b in yt_desc_blocks if b).strip()

    # 1º Comentário YouTube Shorts (curto, pedindo comentário de 1 palavra)
    kw, q = SocialScriptGenerator._resolve_comment_cta('', '', title, 'robos-humanoides')
    yt_comment = f"💬 {q} 👇"

    # Legenda TikTok (curta, direta, com hashtags)
    tt_tags = ' '.join(f"#{t}" for t in (hashtags[:6] or ['ia', 'tecnologia', 'robotica', 'futuro', 'umfuturoproximo']))
    tt_caption = f"{title}\n\n{body}\n\n{tt_tags}".strip() if body else f"{title}\n\n{tt_tags}".strip()
    tt_caption = tt_caption[:2200]

    # Post X.com (manual)
    x_body_snippet = body.splitlines()[0][:150].strip() if body else ''
    x_post_text = f"{title}\n\n{x_body_snippet}\n\n🔗 {site_url}".strip()
    if len(x_post_text) > 275:
        x_post_text = f"{title[:210].rstrip()}\n\n🔗 {site_url}"
    x_post_no_link = f"{title}\n\n{x_body_snippet}".strip()[:275]
    x_reply_text = f"Leia mais análises e novidades sobre IA e tecnologia no portal: {site_url}"

    return {
        'title': title,
        'yt_title': yt_title,
        'yt_description': yt_description,
        'yt_tags': yt_tags[:15],
        'yt_comment': yt_comment,
        'tt_caption': tt_caption,
        'x_post_text': x_post_text,
        'x_post_no_link': x_post_no_link,
        'x_reply_text': x_reply_text,
        'links_url': links_url,
        'x_handle': x_handle,
    }


def _find_history_match(
    media_id: str,
    permalink: str,
    caption: str,
    history: Dict[str, Any],
    articles: List[Dict[str, Any]],
) -> Tuple[Optional[str], bool]:
    """
    Verifica se o Reel do Instagram já existe no histórico ou pertence a uma matéria do portal.
    Retorna `(matched_slug, is_portal_article)`.
    """
    target_code = _normalize_ig_url(permalink)

    # 1. Match exato por media_id ou shortcode do permalink em social_history.json
    for slug, h in (history or {}).items():
        if not isinstance(h, dict):
            continue
        hist_mid = str(h.get('instagram_media_id') or '').strip()
        hist_code = _normalize_ig_url(h.get('instagram_url') or '')
        if (media_id and hist_mid and media_id == hist_mid) or (target_code and hist_code and target_code == hist_code):
            is_ext = (h.get('source_origin') == 'externo_muse') or slug.startswith('muse-')
            return slug, (not is_ext)

    # 2. Match por legenda com arquivos locais de matérias do portal
    cap_lower = (caption or '').lower().strip()
    cap_first = cap_lower.splitlines()[0].strip() if cap_lower else ''
    for slug, h in (history or {}).items():
        if slug.startswith('muse-') or (isinstance(h, dict) and h.get('source_origin') == 'externo_muse'):
            continue
        if slug and slug in cap_lower:
            return slug, True
        slug_dir = OUTPUT_DIR / slug
        for cf in ('caption_instagram.txt', 'caption_tiktok.txt'):
            cpath = slug_dir / cf
            if cpath.exists():
                try:
                    local_first = cpath.read_text(encoding='utf-8', errors='replace').strip().splitlines()[0].strip().lower()
                    if len(local_first) >= 24 and (local_first[:28] in cap_first or cap_first[:28] in local_first):
                        return slug, True
                except Exception:
                    pass

    # 3. Match explícito se citar /noticia/<slug> do portal
    for art in articles:
        s = art.get('slug') or ''
        if s and f'/noticia/{s}' in cap_lower:
            return s, True

    return None, False


def _norm_compare_title(text: str) -> str:
    """Normaliza título/legenda para detectar vídeos já publicados manualmente no TikTok."""
    import unicodedata
    s = HASHTAG_RE.sub('', text or '')
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn')
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def _fetch_tiktok_existing_titles(handle: str = '@umfuturoproximonews') -> List[str]:
    """
    Consulta rapidamente os títulos/descrições dos vídeos já públicos no perfil do TikTok
    (via yt-dlp local + fallback do último snapshot em data/intelligence/state.json)
    para evitar reenviar ao Inbox vídeos que o usuário já publicou manualmente.
    """
    titles: List[str] = []
    clean_handle = handle if handle.startswith('@') else f'@{handle}'

    # 1. Tentativa ao vivo via yt-dlp com cache curto compartilhado (evita HTTP 429 no run_daily)
    try:
        from .tiktok_cache import fetch_tiktok_public_entries_cached

        for entry in fetch_tiktok_public_entries_cached(handle=clean_handle, max_entries=30, ttl_minutes=45):
            t = (entry.get('title') or entry.get('description') or '').strip()
            if t:
                titles.append(_norm_compare_title(t))
    except Exception as e:
        logger.debug("Aviso ao consultar perfil TikTok via yt-dlp para dedup: %s", e)

    # 2. Complementa com o último snapshot local do Intelligence Hub
    try:
        import json
        st_path = Path(__file__).resolve().parent.parent.parent / 'data' / 'intelligence' / 'state.json'
        if st_path.exists():
            st = json.loads(st_path.read_text(encoding='utf-8'))
            for post in (st.get('own_metrics') or {}).get('social_posts') or []:
                if post.get('platform') == 'tiktok':
                    t = (post.get('title') or '').strip()
                    if t:
                        titles.append(_norm_compare_title(t))
    except Exception:
        pass

    return [t for t in set(titles) if len(t) >= 12]


def _already_on_tiktok_profile(title: str, existing_norm_titles: List[str]) -> bool:
    """Retorna True se o título do vídeo já estiver publicado no perfil público do TikTok."""
    from difflib import SequenceMatcher
    cand = _norm_compare_title(title)
    if len(cand) < 12 or not existing_norm_titles:
        return False
    for ex in existing_norm_titles:
        if cand[:28] in ex or ex[:28] in cand:
            return True
        if SequenceMatcher(None, cand[:70], ex[:70]).ratio() >= 0.72:
            return True
    return False


def _download_instagram_video(media_url: str, dest_path: Path) -> Path:
    """Baixa o MP4 do Reel diretamente da CDN retornada pela Instagram Graph API."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("⬇️ Baixando MP4 do Instagram para %s...", dest_path)
    with requests.get(media_url, stream=True, timeout=90) as resp:
        resp.raise_for_status()
        with open(dest_path, 'wb') as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
    size_kb = dest_path.stat().st_size // 1024
    if size_kb < 20:
        raise RuntimeError(f"Arquivo baixado do Instagram parece inválido ({size_kb} KB).")
    logger.info("✅ Vídeo baixado (%d KB): %s", size_kb, dest_path.name)
    return dest_path


def fetch_instagram_reels(limit: int = 25) -> List[Dict[str, Any]]:
    """Lista os Reels/Vídeos recentes do perfil configurado via Instagram Graph API v22.0."""
    tokens = load_social_tokens()
    ig = tokens.get('instagram', {})
    access_token = (ig.get('access_token') or '').strip()
    if not access_token:
        raise RuntimeError("Instagram não configurado em data/social_tokens.json.")

    base_url = 'https://graph.instagram.com/v22.0' if access_token.startswith('IGA') else 'https://graph.facebook.com/v22.0'
    uid = (ig.get('ig_user_id') or '').strip() or 'me'

    if uid == 'me' or 'graph.instagram.com' in base_url:
        prof_res = requests.get(
            f"{base_url}/{'me' if 'graph.instagram.com' in base_url else uid}",
            params={'fields': 'user_id,id,username', 'access_token': access_token},
            timeout=15,
        )
        if prof_res.ok:
            pdata = prof_res.json()
            uid = str(pdata.get('user_id') or pdata.get('id') or uid)

    res = requests.get(
        f"{base_url}/{uid}/media",
        params={
            'fields': 'id,caption,media_type,media_product_type,permalink,timestamp,media_url,thumbnail_url',
            'limit': max(5, min(limit, 50)),
            'access_token': access_token,
        },
        timeout=20,
    )
    res.raise_for_status()
    items = res.json().get('data') or []
    reels = [
        m for m in items
        if (m.get('media_type') or '').upper() == 'VIDEO'
        or 'REEL' in (m.get('media_product_type') or '').upper()
    ]
    return reels


def sync_external_instagram_reels(
    settings_path: Optional[str] = None,
    platforms: str = 'tiktok,youtube',
    max_items: int = 5,
    limit_scan: int = 25,
    tiktok_mode: str = 'auto',
    yt_privacy: str = '',
    yt_post_comment: Optional[bool] = None,
    yt_publish_now: bool = False,
    only_url: Optional[str] = None,
    dry_run: bool = False,
    force: bool = False,
    approved_queue: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Detecta vídeos externos (ex.: Meta Muse) publicados no Instagram e realiza o cross-posting
    automático para TikTok e YouTube Shorts (além de gerar copy pronta para o X.com).
    """
    settings = load_settings(settings_path)
    social_cfg = settings.get('social', {})
    site_url = settings.get('site', {}).get('url', 'https://umfuturoproximo.com.br').rstrip('/')
    x_handle = social_cfg.get('x_handle', '@umfuturoproximo')

    eff_yt_privacy = (yt_privacy or social_cfg.get('youtube_privacy', 'public')).strip().lower()
    eff_yt_comment = social_cfg.get('youtube_post_comment', True) if yt_post_comment is None else yt_post_comment
    eff_yt_schedule = bool(social_cfg.get('youtube_schedule_enabled', True)) and not yt_publish_now and eff_yt_privacy == 'public'
    yt_schedule_hours = social_cfg.get('youtube_schedule_hours') or ['08:00', '18:00']
    eff_yt_synthetic = bool(social_cfg.get('youtube_synthetic_media', True))

    plat_tokens = [p.strip().lower() for p in (platforms or 'tiktok,youtube').split(',') if p.strip()]
    want_tt = 'all' in plat_tokens or 'tiktok' in plat_tokens
    want_yt = 'all' in plat_tokens or 'youtube' in plat_tokens or 'shorts' in plat_tokens

    tokens = load_social_tokens()
    tt_tok = tokens.get('tiktok', {})
    tt_pub = TikTokPublisher(
        client_key=tt_tok.get('client_key', ''),
        client_secret=tt_tok.get('client_secret', ''),
        access_token=tt_tok.get('access_token', ''),
        refresh_token=tt_tok.get('refresh_token', ''),
        expires_at=float(tt_tok.get('expires_at') or 0.0),
        on_token_refreshed=lambda updated: update_platform_tokens('tiktok', updated),
    )
    yt_pub = YouTubePublisher()

    history = load_social_history()
    try:
        articles = fetch_supabase_articles(settings=settings, include_drafts=True, limit=100)
    except Exception as e:
        logger.warning("Aviso ao consultar artigos do Supabase (seguindo apenas com histórico local): %s", e)
        articles = []

    reels = fetch_instagram_reels(limit=limit_scan)
    tiktok_existing_titles = _fetch_tiktok_existing_titles(social_cfg.get('handle', '@umfuturoproximonews')) if want_tt else []
    target_only_code = _normalize_ig_url(only_url) if only_url else ''

    summary: Dict[str, Any] = {
        'scanned_reels': len(reels),
        'external_detected': 0,
        'processed': 0,
        'published_tiktok': 0,
        'published_youtube': 0,
        'skipped_portal': 0,
        'skipped_up_to_date': 0,
        'skipped_unapproved': 0,
        'errors': 0,
        'items': [],
    }

    for media in reels:
        mid = str(media.get('id') or '')
        permalink = media.get('permalink') or ''
        shortcode = _normalize_ig_url(permalink)
        caption = media.get('caption') or ''
        media_url = media.get('media_url') or ''
        published_at = media.get('timestamp') or ''

        if target_only_code and shortcode != target_only_code:
            continue

        matched_slug, is_portal = _find_history_match(mid, permalink, caption, history, articles)
        if is_portal:
            summary['skipped_portal'] += 1
            continue

        summary['external_detected'] += 1
        parts = _extract_caption_parts(caption)
        slug = matched_slug or _build_muse_slug(parts['title'], shortcode)
        hist_entry = dict(history.get(slug) or {})

        q_targets: Optional[Dict[str, Any]] = None
        if approved_queue is not None and not only_url and not force:
            q_item = approved_queue.get(slug)
            if not q_item or q_item.get('decision') != 'approved':
                summary['skipped_unapproved'] += 1
                continue
            q_targets = q_item.get('targets') or {}

        tt_done = hist_entry.get('tiktok_status') in ('published', 'inbox', 'Sim', 'Inbox')
        yt_done = hist_entry.get('youtube_status') in ('published', 'scheduled', 'private', 'Sim', 'Agendado', 'Privado')

        # Se o usuário já postou manualmente no TikTok, detecta no perfil público e marca sem reenviar!
        if want_tt and not tt_done and not force and _already_on_tiktok_profile(parts['title'], tiktok_existing_titles):
            logger.info("⏭️ Vídeo '%s' já está publicado no perfil do TikTok — marcando no histórico sem reenviar.", parts['title'])
            hist_entry['tiktok_status'] = 'published'
            hist_entry['tiktok_privacy'] = 'EXISTING_ON_PROFILE'
            history[slug] = hist_entry
            save_social_history(history)
            tt_done = True

        item_want_tt = want_tt and (True if q_targets is None else bool(q_targets.get('tiktok', True)))
        item_want_yt = want_yt and (True if q_targets is None else bool(q_targets.get('youtube', True)))

        needs_tt = item_want_tt and (force or not tt_done)
        needs_yt = item_want_yt and (force or not yt_done)

        if not (needs_tt or needs_yt):
            summary['skipped_up_to_date'] += 1
            continue

        if summary['processed'] >= max_items:
            break

        copy_pack = _build_crosspost_copy(
            caption=caption,
            ig_permalink=permalink,
            site_url=site_url,
            x_handle=x_handle,
        )

        item_report: Dict[str, Any] = {
            'slug': slug,
            'title': copy_pack['title'],
            'instagram_media_id': mid,
            'instagram_url': permalink,
            'needs_tiktok': needs_tt,
            'needs_youtube': needs_yt,
            'has_media_url': bool(media_url),
        }

        if dry_run:
            item_report['status'] = 'dry_run_pending'
            item_report['yt_title'] = copy_pack['yt_title']
            summary['processed'] += 1
            summary['items'].append(item_report)
            continue

        try:
            # 1. Garante o MP4 local (reutiliza se já baixado anteriormente)
            existing_mp4 = Path(hist_entry['reel_mp4']) if hist_entry.get('reel_mp4') else None
            local_mp4 = existing_mp4 if (existing_mp4 and existing_mp4.exists()) else (OUTPUT_DIR / slug / 'muse_reel.mp4')
            if not local_mp4.exists():
                if not media_url:
                    raise RuntimeError(
                        "A API do Instagram não retornou `media_url` para este vídeo (pode ser vídeo com áudio protegido por direitos autorais)."
                    )
                _download_instagram_video(media_url, local_mp4)

            item_report['reel_mp4'] = str(local_mp4)

            # Atualiza base no histórico
            hist_entry.update({
                'title': f"{copy_pack['title']} (Muse)",
                'article_url': copy_pack['links_url'],
                'source_origin': 'externo_muse',
                'instagram_status': 'published',
                'instagram_media_id': mid,
                'instagram_url': permalink,
                'instagram_published_at': hist_entry.get('instagram_published_at') or published_at,
                'reel_mp4': str(local_mp4),
                'last_synced_at': datetime.now().isoformat(),
            })

            # Gera/atualiza rascunho manual do X.com
            try:
                export_x_manual_pack(
                    slug=slug,
                    title=hist_entry['title'],
                    article_url=copy_pack['links_url'],
                    x_post_text=copy_pack['x_post_text'],
                    x_post_no_link=copy_pack['x_post_no_link'],
                    x_reply_text=copy_pack['x_reply_text'],
                    video_path=local_mp4,
                    x_handle=x_handle,
                )
            except Exception as x_err:
                logger.warning("Aviso ao salvar rascunho X.com para %s: %s", slug, x_err)

            # 2. Publicação no TikTok
            if needs_tt:
                if not tt_pub.is_configured():
                    item_report['tiktok'] = 'skipped_not_authenticated'
                else:
                    try:
                        tt_res = tt_pub.publish_video(
                            video_path=local_mp4,
                            caption=copy_pack['tt_caption'],
                            mode=tiktok_mode,
                        )
                        tt_st = 'inbox' if tt_res.get('mode') == 'inbox' else 'published'
                        hist_entry['tiktok_status'] = tt_st
                        hist_entry['tiktok_publish_id'] = tt_res.get('publish_id', '')
                        hist_entry['tiktok_privacy'] = tt_res.get('privacy', '')
                        hist_entry['tiktok_published_at'] = datetime.now().isoformat()
                        item_report['tiktok'] = f"{tt_st} ({tt_res.get('privacy')})"
                        summary['published_tiktok'] += 1
                    except Exception as e:
                        logger.error("❌ Falha TikTok (Muse %s): %s", slug, e)
                        item_report['tiktok'] = f"error: {e}"
                        summary['errors'] += 1

            # 3. Publicação no YouTube Shorts
            if needs_yt:
                if not yt_pub.is_configured():
                    item_report['youtube'] = 'skipped_not_authenticated'
                else:
                    try:
                        yt_publish_at = (
                            compute_next_schedule_slot(history, schedule_hours=yt_schedule_hours)
                            if eff_yt_schedule
                            else None
                        )
                        yt_res = yt_pub.publish_short(
                            video_path=local_mp4,
                            title=copy_pack['yt_title'],
                            description=copy_pack['yt_description'],
                            tags=copy_pack['yt_tags'],
                            privacy_status=eff_yt_privacy,
                            post_comment=eff_yt_comment,
                            comment_text=copy_pack['yt_comment'],
                            publish_at=yt_publish_at,
                            contains_synthetic_media=eff_yt_synthetic,
                        )
                        yt_url = yt_res.get('url') or yt_res.get('shorts_url') or yt_res.get('watch_url') or ''
                        actual_priv = yt_res.get('privacy_status') or eff_yt_privacy
                        yt_st = 'scheduled' if actual_priv == 'scheduled' else ('private' if actual_priv == 'private' else 'published')
                        hist_entry['youtube_status'] = yt_st
                        hist_entry['youtube_video_id'] = yt_res.get('video_id', '')
                        hist_entry['youtube_url'] = yt_url
                        hist_entry['youtube_privacy'] = actual_priv
                        if yt_res.get('scheduled_publish_at'):
                            hist_entry['youtube_scheduled_at'] = yt_res['scheduled_publish_at']
                            if eff_yt_comment and copy_pack.get('yt_comment'):
                                hist_entry['youtube_pending_comment'] = copy_pack['yt_comment']
                        if yt_res.get('comment_id'):
                            hist_entry['youtube_comment_id'] = yt_res['comment_id']
                        hist_entry['youtube_published_at'] = datetime.now().isoformat()
                        item_report['youtube'] = f"{yt_st}: {yt_url}"
                        summary['published_youtube'] += 1
                    except Exception as e:
                        logger.error("❌ Falha YouTube Shorts (Muse %s): %s", slug, e)
                        item_report['youtube'] = f"error: {e}"
                        summary['errors'] += 1

            history[slug] = hist_entry
            save_social_history(history)
            summary['processed'] += 1
            summary['items'].append(item_report)

        except Exception as e:
            logger.exception("❌ Erro ao processar vídeo Muse (%s): %s", permalink, e)
            item_report['error'] = str(e)
            summary['errors'] += 1
            summary['items'].append(item_report)

    return summary
