"""
Orquestrador do Pipeline de Redes Sociais (@umfuturoproximonews — Instagram & TikTok).

Fluxo completo:
1. Lê matérias publicadas no Supabase cruzadas com as planilhas Google Sheets (IA e Robôs).
2. Filtra notícias ainda não publicadas nas redes (verificando colunas G..J da planilha + histórico local).
3. Decide automaticamente o formato de maior engajamento:
   - 'google_flow': se houver vídeo pronto em data/social/flow_inbox/<slug>.mp4
   - 'video_clip': se houver link de vídeo na coluna K / CLI ou vídeo real embutido na matéria original
   - 'animated_reel': animação vertical 9:16 com Ken Burns + 3 destaques + locução neural pt-BR + legendas
4. Renderiza também capa 9:16, carrossel 4:5 (3 slides) e pacote de prompts para Google Flow.
5. Publica via Instagram Graph API (Reels e/ou Carrossel) e TikTok Content Posting API v2 (Direct ou Inbox).
6. Registra links/IDs publicados nas colunas G..J da planilha Google Sheets e em data/social/social_history.json.
"""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import requests

from ..auth import get_credentials
from ..pipeline_supabase import load_settings
from ..supabase_publisher import slugify
from .google_flow import export_google_flow_pack
from .instagram_publisher import InstagramPublisher
from .media_builder import (
    probe_video_info,
    render_9x16_frame_overlay,
    render_animated_news_reel,
    render_carousel_slides,
    render_progressive_highlight_cards,
    render_reel_cover,
    render_vertical_video_from_clip,
    resolve_article_image,
    synthesize_voice_and_srt,
)
from .media_hoster import PublicMediaHoster
from .oauth_helper import load_social_tokens, update_platform_tokens
from .script_generator import SocialScriptGenerator
from .tiktok_publisher import TikTokPublisher
from .video_extractor import (
    discover_embedded_video_url,
    download_and_clip_video,
    find_flow_inbox_video,
)

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = BASE_DIR / 'data' / 'social' / 'output'
HISTORY_FILE = BASE_DIR / 'data' / 'social' / 'social_history.json'


def load_social_history() -> Dict[str, Any]:
    if not HISTORY_FILE.exists():
        return {}
    try:
        return json.loads(HISTORY_FILE.read_text(encoding='utf-8'))
    except Exception:
        return {}


def save_social_history(history: Dict[str, Any]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding='utf-8')


class SocialSheetsTracker:
    """Lê colunas A:K e atualiza colunas G:J (Instagram / TikTok) nas planilhas Google Sheets."""

    def __init__(self, credentials):
        from googleapiclient.discovery import build
        self.service = build('sheets', 'v4', credentials=credentials)
        self.sheets = self.service.spreadsheets()
        self._resolved_tabs: Dict[str, str] = {}

    def _get_tab(self, spreadsheet_id: str, preferred: str = 'Página1') -> str:
        if spreadsheet_id in self._resolved_tabs:
            return self._resolved_tabs[spreadsheet_id]
        try:
            meta = self.sheets.get(spreadsheetId=spreadsheet_id, fields='sheets.properties.title').execute()
            titles = [s['properties']['title'] for s in meta.get('sheets', [])]
            chosen = preferred if preferred in titles else (titles[0] if titles else preferred)
        except Exception:
            chosen = preferred
        self._resolved_tabs[spreadsheet_id] = chosen
        return chosen

    def read_rows_by_slug(self, sources: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Mapeia todas as linhas das planilhas pelo slug da matéria."""
        mapping: Dict[str, Dict[str, Any]] = {}
        for src in sources:
            sid = src['spreadsheet_id']
            tab = self._get_tab(sid, src.get('sheet_name', 'Página1'))
            try:
                res = self.sheets.values().get(
                    spreadsheetId=sid,
                    range=f"{tab}!A:K",
                    valueRenderOption='FORMATTED_VALUE',
                ).execute()
                vals = res.get('values', [])
                if not vals:
                    continue
                header = vals[0]
                has_social_header = len(header) >= 9 and any('insta' in str(c).lower() for c in header[6:10])
                for row_idx, row in enumerate(vals[1:], start=2):
                    while len(row) < 11:
                        row.append('')
                    title = row[1].strip()
                    if not title:
                        continue
                    portal_url = row[5].strip()
                    slug = (
                        portal_url.rstrip('/').split('/')[-1]
                        if portal_url and '/noticia/' in portal_url
                        else slugify(title)
                    )
                    mapping[slug] = {
                        'source_id': src.get('id', 'sheet'),
                        'spreadsheet_id': sid,
                        'sheet_name': tab,
                        'has_social_header': has_social_header,
                        'row_number': row_idx,
                        'date': row[0].strip(),
                        'title': title,
                        'summary': row[2].strip(),
                        'source_url': row[3].strip(),
                        'portal_status': row[4].strip(),
                        'portal_url': portal_url,
                        'ig_status': row[6].strip(),
                        'ig_url': row[7].strip(),
                        'tt_status': row[8].strip(),
                        'tt_url': row[9].strip(),
                        'video_override': row[10].strip(),
                        'category_name': src.get('category_name', 'Inteligência Artificial'),
                        'category_slug': src.get('category_slug', 'inteligencia-artificial'),
                    }
            except Exception as e:
                logger.warning("Não foi possível ler colunas sociais da planilha %s: %s", src.get('id'), e)
        return mapping

    def update_social_status(
        self,
        sheet_info: Dict[str, Any],
        ig_status: Optional[str] = None,
        ig_url: Optional[str] = None,
        tt_status: Optional[str] = None,
        tt_url: Optional[str] = None,
    ) -> None:
        if not sheet_info or not sheet_info.get('spreadsheet_id'):
            return
        sid = sheet_info['spreadsheet_id']
        tab = sheet_info['sheet_name']
        row_num = sheet_info['row_number']
        updates = []

        if not sheet_info.get('has_social_header'):
            updates.append({
                'range': f"{tab}!G1:K1",
                'values': [['Instagram', 'InstagramUrl', 'TikTok', 'TikTokUrl', 'VideoFonte']],
            })
            sheet_info['has_social_header'] = True

        if ig_status is not None:
            updates.append({'range': f"{tab}!G{row_num}", 'values': [[ig_status]]})
        if ig_url is not None:
            updates.append({'range': f"{tab}!H{row_num}", 'values': [[ig_url]]})
        if tt_status is not None:
            updates.append({'range': f"{tab}!I{row_num}", 'values': [[tt_status]]})
        if tt_url is not None:
            updates.append({'range': f"{tab}!J{row_num}", 'values': [[tt_url]]})

        if not updates:
            return
        try:
            self.sheets.values().batchUpdate(
                spreadsheetId=sid,
                body={'valueInputOption': 'USER_ENTERED', 'data': updates},
            ).execute()
            logger.info("📊 Planilha atualizada (linha %d): IG=%s | TT=%s", row_num, ig_status or '-', tt_status or '-')
        except Exception as e:
            logger.warning("Falha ao atualizar status social na planilha (linha %d): %s", row_num, e)


def fetch_supabase_articles(
    settings: Dict[str, Any],
    slug: Optional[str] = None,
    include_drafts: bool = False,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    sup = settings.get('supabase', {})
    key = sup.get('service_role_key') or sup.get('publishable_key')
    url = sup['url'].rstrip('/')
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
    }
    params = [
        'select=id,title,slug,excerpt,content,category_name,category_slug,image_url,source_url,status,is_featured,sheet_source,sheet_row,published_at',
        'order=published_at.desc',
        f'limit={limit}',
    ]
    if slug:
        params.append(f'slug=eq.{slug}')
    elif not include_drafts:
        params.append('status=eq.published')

    r = requests.get(f"{url}/rest/v1/articles?{'&'.join(params)}", headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()


UFP_SOCIAL_COMMENT_RE = re.compile(r'<!--\s*ufp-social:(\{[\s\S]*?\})\s*-->\s*', re.IGNORECASE)


def _is_valid_http_url(url: Optional[str]) -> bool:
    if not url or not isinstance(url, str):
        return False
    u = url.strip().lower()
    return u.startswith('http://') or u.startswith('https://')


def merge_social_posts_into_content(raw_content: str, social_updates: Dict[str, Dict[str, Any]]) -> str:
    """
    Mescla metadados de publicação nas redes sociais no comentário HTML invisível
    <!-- ufp-social:{...} --> usado pelo portal Next.js (lib/article-meta.ts).
    Preserva outros comentários (ufp-cat, ufp-youtube) e outras redes já salvas.
    """
    content = raw_content or ''
    existing: Dict[str, Dict[str, Any]] = {}
    for m in UFP_SOCIAL_COMMENT_RE.finditer(content):
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, dict):
                existing.update(parsed)
        except Exception:
            pass

    for platform, entry in (social_updates or {}).items():
        if not entry or not isinstance(entry, dict):
            continue
        p_key = str(platform).strip().lower()
        if p_key not in ('instagram', 'tiktok', 'youtube', 'x', 'linkedin'):
            continue

        raw_url = (entry.get('url') or '').strip() if isinstance(entry.get('url'), str) else ''
        raw_status = (entry.get('status') or '').strip().lower()
        published_at = entry.get('published_at') or datetime.now(timezone.utc).isoformat()

        if _is_valid_http_url(raw_url):
            existing[p_key] = {
                'url': raw_url,
                'status': 'published',
                'published_at': published_at,
            }
        elif raw_status == 'inbox':
            # Não sobrescreve um link público já cadastrado com status inbox
            prev = existing.get(p_key) or {}
            if not _is_valid_http_url(prev.get('url')):
                existing[p_key] = {
                    'status': 'inbox',
                    'published_at': published_at,
                }

    cleaned = UFP_SOCIAL_COMMENT_RE.sub('', content).lstrip('\n')
    if not existing:
        return cleaned

    serialized = json.dumps(existing, ensure_ascii=False, separators=(',', ':')).replace('-->', '--\\u003e')
    return f"<!-- ufp-social:{serialized} -->\n{cleaned}"


def sync_article_social_posts_to_supabase(
    settings: Dict[str, Any],
    slug: str,
    social_updates: Dict[str, Dict[str, Any]],
) -> bool:
    """Atualiza o artigo no Supabase com as marcações e links das redes sociais."""
    if not slug or not social_updates:
        return False

    sup = settings.get('supabase', {})
    key = sup.get('service_role_key') or sup.get('publishable_key')
    url = (sup.get('url') or '').rstrip('/')
    if not url or not key:
        logger.warning("Supabase não configurado para sincronizar links sociais de '%s'.", slug)
        return False

    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
        'Prefer': 'return=minimal',
    }

    try:
        res = requests.get(
            f"{url}/rest/v1/articles",
            params={'select': 'id,slug,content', 'slug': f'eq.{slug}', 'limit': '1'},
            headers={'apikey': key, 'Authorization': f'Bearer {key}'},
            timeout=15,
        )
        res.raise_for_status()
        rows = res.json()
        if not rows:
            logger.warning("Artigo '%s' não encontrado no Supabase para marcar redes sociais.", slug)
            return False

        row = rows[0]
        old_content = row.get('content') or ''
        new_content = merge_social_posts_into_content(old_content, social_updates)
        if new_content == old_content:
            return True

        patch_res = requests.patch(
            f"{url}/rest/v1/articles",
            params={'id': f"eq.{row['id']}"},
            headers=headers,
            json={
                'content': new_content,
                'updated_at': datetime.now(timezone.utc).isoformat(),
            },
            timeout=15,
        )
        patch_res.raise_for_status()
        logger.info("🌐 Site/Supabase atualizado com links sociais para '%s': %s", slug, list(social_updates.keys()))
        return True
    except Exception as e:
        logger.warning("Falha ao sincronizar links sociais no Supabase para '%s': %s", slug, e)
        return False


def sync_social_history_to_supabase(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Sincroniza todo o histórico local (data/social/social_history.json) com o Supabase."""
    history = load_social_history()
    synced = 0
    skipped = 0
    failed = 0
    details = []

    for slug, entry in history.items():
        if not isinstance(entry, dict):
            continue
        updates: Dict[str, Dict[str, Any]] = {}

        ig_url = entry.get('instagram_url') or ''
        if entry.get('instagram_status') == 'published' and _is_valid_http_url(ig_url):
            updates['instagram'] = {
                'url': ig_url,
                'status': 'published',
                'published_at': entry.get('instagram_published_at') or entry.get('last_generated_at'),
            }

        tt_status = entry.get('tiktok_status') or ''
        tt_url = entry.get('tiktok_url') or ''
        if _is_valid_http_url(tt_url):
            updates['tiktok'] = {
                'url': tt_url,
                'status': 'published',
                'published_at': entry.get('tiktok_published_at') or entry.get('last_generated_at'),
            }
        elif tt_status == 'inbox':
            updates['tiktok'] = {
                'status': 'inbox',
                'published_at': entry.get('tiktok_published_at') or entry.get('last_generated_at'),
            }

        if not updates:
            skipped += 1
            continue

        ok = sync_article_social_posts_to_supabase(settings, slug, updates)
        if ok:
            synced += 1
            details.append({'slug': slug, 'platforms': list(updates.keys()), 'ok': True})
        else:
            failed += 1
            details.append({'slug': slug, 'platforms': list(updates.keys()), 'ok': False})

    return {'synced': synced, 'skipped': skipped, 'failed': failed, 'details': details}


def build_social_assets_for_article(
    article: Dict[str, Any],
    settings: Dict[str, Any],
    mode: str = 'auto',
    video_override: str = '',
    voice: str = '',
    tts_provider: str = '',
    voicebox_profile: str = '',
    voicebox_model_size: str = '',
    voicebox_speed: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Gera todos os arquivos prontos de uma notícia em data/social/output/<slug>/:
    - <slug>_reel.mp4 (1080x1920 H.264 + AAC)
    - <slug>_cover.jpg (1080x1920)
    - <slug>_slide1..3.jpg (1080x1350 carrossel)
    - caption_instagram.txt e caption_tiktok.txt
    - metadata.json + pacote Google Flow em data/social/flow_prompts/<slug>.md
    """
    portal_cfg = settings.get('portal', {})
    social_cfg = settings.get('social', {})
    ollama_cfg = settings.get('ollama', {})

    portal_base_url = portal_cfg.get('base_url', 'https://umfuturoproximo.com.br').rstrip('/')
    portal_domain = portal_base_url.replace('https://', '').replace('http://', '')
    social_handle = social_cfg.get('handle', '@umfuturoproximonews')
    chosen_provider = tts_provider or social_cfg.get('tts_provider', 'voicebox')
    chosen_voice = voice or social_cfg.get('tts_voice', 'pt-BR-AntonioNeural')
    tts_rate = social_cfg.get('tts_rate', '+6%')
    vb_dir = social_cfg.get('voicebox_dir', r'C:\Projetos\voice')
    vb_profile = voicebox_profile or social_cfg.get('voicebox_profile', 'Minha Voz')
    vb_model = voicebox_model_size or social_cfg.get('voicebox_model_size', '0.6B')
    vb_lang = social_cfg.get('voicebox_language', 'pt')
    vb_speed = float(voicebox_speed) if voicebox_speed is not None else float(social_cfg.get('voicebox_speed', 1.04))

    slug = article.get('slug') or slugify(article['title'])
    article = dict(article)
    article['slug'] = slug
    article['url'] = f"{portal_base_url}/noticia/{slug}"

    art_out_dir = OUTPUT_DIR / slug
    art_out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Roteiro falado, legendas sociais, bullets e prompt Google Flow via Ollama
    script_gen = SocialScriptGenerator(
        base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
        model=ollama_cfg.get('model', 'gemma4:12b'),
        portal_base_url=portal_base_url,
        social_handle=social_handle,
    )
    script_pkg = script_gen.generate_package(article)

    # 2. Imagem de capa e pacote Google Flow
    cover_img_path = resolve_article_image(article, portal_base_url=portal_base_url)
    flow_pack = export_google_flow_pack(article, script_pkg, cover_image_path=cover_img_path)

    # 3. Locução na sua voz clonada (Voicebox Qwen3-TTS) ou Edge-TTS + legendas .srt
    narration_mp3 = art_out_dir / f"{slug}_voice.mp3"
    subtitles_srt = art_out_dir / f"{slug}_subs.srt"
    tts_res = synthesize_voice_and_srt(
        text=script_pkg['narration_script'],
        audio_dest=narration_mp3,
        srt_dest=subtitles_srt,
        tts_provider=chosen_provider,
        voice=chosen_voice,
        rate=tts_rate,
        voicebox_dir=vb_dir,
        voicebox_profile=vb_profile,
        voicebox_model_size=vb_model,
        voicebox_language=vb_lang,
        voicebox_speed=vb_speed,
    )
    if not tts_res.get('ok') or not narration_mp3.exists():
        raise RuntimeError(f"Falha ao gerar locução ({chosen_provider}) para '{slug}'")
    voice_used_label = tts_res.get('voice_label', chosen_voice)

    audio_dur = probe_video_info(narration_mp3)['duration'] or 20.0

    # 4. Decisão inteligente do modo de vídeo 9:16 antes de montar o overlay
    effective_mode = mode
    clipped_video: Optional[Path] = None

    if mode in ('auto', 'flow', 'google_flow'):
        flow_vid = find_flow_inbox_video(slug)
        if flow_vid:
            clipped_video = flow_vid
            effective_mode = 'google_flow'
        elif mode in ('flow', 'google_flow') and video_override and Path(video_override).exists():
            clipped_video = Path(video_override)
            effective_mode = 'google_flow'

    if not clipped_video and mode in ('auto', 'clip', 'video_clip'):
        candidate_video_src = video_override.strip() if video_override else ''
        if not candidate_video_src and article.get('source_url'):
            candidate_video_src = discover_embedded_video_url(article['source_url']) or ''

        if candidate_video_src:
            clipped_video = download_and_clip_video(
                video_url_or_path=candidate_video_src,
                slug=slug,
                target_duration=audio_dur,
                article_title=article['title'],
                ollama_base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
                ollama_model=ollama_cfg.get('model', 'gemma4:12b'),
            )
            if clipped_video:
                effective_mode = 'video_clip'

    if not (clipped_video and effective_mode in ('video_clip', 'google_flow')):
        effective_mode = 'animated_reel'

    # 5. Overlay Editorial Full-Bleed 9:16 + Cards Progressivos + Capa + Carrossel 4:5
    frame_png = art_out_dir / f"{slug}_frame.png"
    render_9x16_frame_overlay(
        headline=script_pkg['hook_headline'],
        category_name=script_pkg['category_name'],
        dest_png=frame_png,
        portal_domain=portal_domain,
        social_handle=social_handle,
        headline_marked=script_pkg.get('hook_headline_marked', ''),
        mode_hint=effective_mode,
    )

    cover_jpg = art_out_dir / f"{slug}_cover.jpg"
    render_reel_cover(cover_img_path, frame_png, cover_jpg)

    carousel_slides = render_carousel_slides(
        cover_image_path=cover_img_path,
        script_pkg=script_pkg,
        out_dir=art_out_dir,
        portal_domain=portal_domain,
        social_handle=social_handle,
    )

    progressive_cards, cta_toast_png = render_progressive_highlight_cards(
        bullets=script_pkg['bullets'],
        out_dir=art_out_dir,
        slug=slug,
        portal_domain=portal_domain,
        social_handle=social_handle,
    )

    # Por padrão keep_original_clip_audio=0.0 para impedir silenciamento por trilha com copyright no TikTok
    keep_clip_audio = float(social_cfg.get('keep_original_clip_audio', 0.0))

    reel_mp4 = art_out_dir / f"{slug}_reel.mp4"
    if clipped_video and effective_mode in ('video_clip', 'google_flow'):
        render_vertical_video_from_clip(
            source_video=clipped_video,
            frame_overlay_png=frame_png,
            narration_mp3=narration_mp3,
            subtitles_srt=subtitles_srt,
            output_mp4=reel_mp4,
            duck_original_audio=keep_clip_audio if effective_mode == 'video_clip' else 0.0,
            cta_toast_png=cta_toast_png,
        )
    else:
        render_animated_news_reel(
            cover_image_path=cover_img_path,
            frame_overlay_png=frame_png,
            highlights_overlay_png=progressive_cards[0] if progressive_cards else None,
            narration_mp3=narration_mp3,
            subtitles_srt=subtitles_srt,
            output_mp4=reel_mp4,
            progressive_card_pngs=progressive_cards,
            cta_toast_png=cta_toast_png,
        )

    # 6. Salva legendas prontas e manifesto JSON
    ig_caption_file = art_out_dir / 'caption_instagram.txt'
    tt_caption_file = art_out_dir / 'caption_tiktok.txt'
    ig_caption_file.write_text(script_pkg['instagram_caption'], encoding='utf-8')
    tt_caption_file.write_text(script_pkg['tiktok_caption'], encoding='utf-8')

    final_vid_info = probe_video_info(reel_mp4)
    manifest = {
        'slug': slug,
        'title': article['title'],
        'article_url': article['url'],
        'mode_used': effective_mode,
        'tts_provider': tts_res.get('provider_used', chosen_provider),
        'voice': voice_used_label,
        'duration_seconds': round(final_vid_info['duration'], 2),
        'resolution': f"{final_vid_info['width']}x{final_vid_info['height']}",
        'reel_mp4': str(reel_mp4),
        'cover_jpg': str(cover_jpg),
        'carousel_slides': [str(p) for p in carousel_slides],
        'caption_instagram_file': str(ig_caption_file),
        'caption_tiktok_file': str(tt_caption_file),
        'flow_pack': flow_pack,
        'script': script_pkg,
        'generated_at': datetime.now().isoformat(),
    }
    (art_out_dir / 'metadata.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def run_social_pipeline(
    settings_path: Optional[str] = None,
    slug: Optional[str] = None,
    max_items: int = 2,
    mode: str = 'auto',
    platforms: str = 'all',
    ig_format: str = 'reel',
    tiktok_mode: str = 'auto',
    video_override: str = '',
    voice: str = '',
    tts_provider: str = '',
    voicebox_profile: str = '',
    voicebox_model_size: str = '',
    voicebox_speed: Optional[float] = None,
    include_drafts: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    """Executa geração e publicação automatizada no Instagram e TikTok."""
    settings = load_settings(settings_path)
    tokens = load_social_tokens()
    history = load_social_history()

    want_ig = platforms in ('all', 'instagram', 'ig')
    want_tt = platforms in ('all', 'tiktok', 'tt')

    ig_tok = tokens.get('instagram', {})
    tt_tok = tokens.get('tiktok', {})

    ig_pub = InstagramPublisher(
        access_token=ig_tok.get('access_token', ''),
        ig_user_id=ig_tok.get('ig_user_id', ''),
    )
    tt_pub = TikTokPublisher(
        client_key=tt_tok.get('client_key', ''),
        client_secret=tt_tok.get('client_secret', ''),
        access_token=tt_tok.get('access_token', ''),
        refresh_token=tt_tok.get('refresh_token', ''),
        expires_at=float(tt_tok.get('expires_at') or 0.0),
        on_token_refreshed=lambda updated: update_platform_tokens('tiktok', updated),
    )

    # Conecta ao Google Sheets para sincronizar status nas colunas G..J
    sheets_tracker = None
    sheet_rows_by_slug: Dict[str, Dict[str, Any]] = {}
    try:
        creds = get_credentials()
        sheets_tracker = SocialSheetsTracker(creds)
        sheet_rows_by_slug = sheets_tracker.read_rows_by_slug(settings.get('sources', []))
    except Exception as e:
        logger.warning("Aviso: sincronização Google Sheets indisponível nesta execução (%s)", e)

    db_articles = fetch_supabase_articles(
        settings=settings,
        slug=slug,
        include_drafts=include_drafts or bool(slug),
        limit=40 if not slug else 5,
    )

    # Se um slug específico foi pedido da planilha mas ainda não está no Supabase, monta a partir da planilha
    if slug and not db_articles and slug in sheet_rows_by_slug:
        sr = sheet_rows_by_slug[slug]
        db_articles = [{
            'title': sr['title'],
            'slug': slug,
            'excerpt': sr['summary'],
            'content': sr['summary'],
            'category_name': sr['category_name'],
            'category_slug': sr['category_slug'],
            'source_url': sr['source_url'],
            'image_url': '',
        }]

    candidates = []
    for art in db_articles:
        s = art['slug']
        hist = history.get(s, {})
        sr = sheet_rows_by_slug.get(s, {})

        ig_done = (hist.get('instagram_status') == 'published') or (sr.get('ig_status', '').lower() == 'sim')
        tt_done = (hist.get('tiktok_status') in ('published', 'inbox')) or (sr.get('tt_status', '').lower() in ('sim', 'inbox'))

        if not force and not slug:
            needs_ig = want_ig and not ig_done
            needs_tt = want_tt and not tt_done
            if not (needs_ig or needs_tt):
                continue

        candidates.append((art, sr))
        if len(candidates) >= max_items:
            break

    sup_cfg = settings.get('supabase', {})
    hoster = PublicMediaHoster(
        supabase_url=sup_cfg.get('url', ''),
        supabase_service_key=sup_cfg.get('service_role_key', ''),
        preferred_provider=settings.get('social', {}).get('media_host_provider', 'auto'),
    )

    summary = {
        'processed': 0,
        'published_instagram': 0,
        'published_tiktok': 0,
        'errors': 0,
        'items': [],
    }

    try:
        for art, sr in candidates:
            s = art['slug']
            eff_video_override = video_override or sr.get('video_override', '')
            if not art.get('source_url') and sr.get('source_url'):
                art['source_url'] = sr['source_url']

            item_report: Dict[str, Any] = {'slug': s, 'title': art['title']}
            try:
                manifest = build_social_assets_for_article(
                    article=art,
                    settings=settings,
                    mode=mode,
                    video_override=eff_video_override,
                    voice=voice,
                    tts_provider=tts_provider,
                    voicebox_profile=voicebox_profile,
                    voicebox_model_size=voicebox_model_size,
                    voicebox_speed=voicebox_speed,
                )
                summary['processed'] += 1
                item_report['mode_used'] = manifest['mode_used']
                item_report['reel_mp4'] = manifest['reel_mp4']

                hist_entry = history.get(s, {})
                hist_entry.update({
                    'title': art['title'],
                    'article_url': manifest['article_url'],
                    'mode_used': manifest['mode_used'],
                    'reel_mp4': manifest['reel_mp4'],
                    'cover_jpg': manifest['cover_jpg'],
                    'carousel_slides': manifest['carousel_slides'],
                    'last_generated_at': datetime.now().isoformat(),
                })

                if dry_run:
                    item_report['status'] = 'dry_run_generated'
                    history[s] = hist_entry
                    save_social_history(history)
                    summary['items'].append(item_report)
                    continue

                # --- PUBLICAÇÃO INSTAGRAM ---
                if want_ig:
                    if not ig_pub.is_configured():
                        item_report['instagram'] = 'skipped_not_authenticated'
                    else:
                        try:
                            ig_caption = manifest['script']['instagram_caption']
                            ig_res = None
                            if ig_format in ('reel', 'both'):
                                ig_res = ig_pub.publish_reel_file(
                                    video_path=Path(manifest['reel_mp4']),
                                    caption=ig_caption,
                                    share_to_feed=True,
                                )
                            if ig_format in ('carousel', 'both'):
                                slide_urls = [hoster.publish_file(Path(p)) for p in manifest['carousel_slides']]
                                car_res = ig_pub.publish_carousel(image_urls=slide_urls, caption=ig_caption)
                                if not ig_res:
                                    ig_res = car_res

                            if ig_res:
                                permalink = ig_res.get('permalink', '')
                                ig_pub_at = datetime.now().isoformat()
                                hist_entry['instagram_status'] = 'published'
                                hist_entry['instagram_url'] = permalink
                                hist_entry['instagram_published_at'] = ig_pub_at
                                if ig_pub.ig_user_id and not ig_tok.get('ig_user_id'):
                                    update_platform_tokens('instagram', {'ig_user_id': ig_pub.ig_user_id})
                                if sheets_tracker and sr:
                                    sheets_tracker.update_social_status(sr, ig_status='Sim', ig_url=permalink)
                                if _is_valid_http_url(permalink):
                                    sync_article_social_posts_to_supabase(
                                        settings,
                                        s,
                                        {'instagram': {'url': permalink, 'status': 'published', 'published_at': ig_pub_at}},
                                    )
                                item_report['instagram'] = permalink
                                summary['published_instagram'] += 1
                        except Exception as ig_err:
                            logger.error("❌ Erro ao publicar no Instagram (%s): %s", s, ig_err)
                            item_report['instagram_error'] = str(ig_err)
                            summary['errors'] += 1

                # --- PUBLICAÇÃO TIKTOK ---
                if want_tt:
                    if not tt_pub.is_configured():
                        item_report['tiktok'] = 'skipped_not_authenticated'
                    else:
                        try:
                            tt_res = tt_pub.publish_video(
                                video_path=Path(manifest['reel_mp4']),
                                caption=manifest['script']['tiktok_caption'],
                                mode=tiktok_mode,
                            )
                            pub_id = tt_res.get('publish_id', '')
                            used_tt_mode = tt_res.get('mode', 'direct')
                            tt_pub_at = datetime.now().isoformat()
                            public_post_ids = tt_res.get('publicaly_available_post_id') or []
                            social_handle_clean = settings.get('social', {}).get('handle', '@umfuturoproximonews').lstrip('@')
                            tt_public_url = (
                                f"https://www.tiktok.com/@{social_handle_clean}/video/{public_post_ids[0]}"
                                if public_post_ids
                                else ''
                            )
                            sheet_tt_label = 'Inbox' if used_tt_mode == 'inbox' else 'Sim'
                            hist_entry['tiktok_status'] = 'inbox' if used_tt_mode == 'inbox' else 'published'
                            hist_entry['tiktok_publish_id'] = pub_id
                            if tt_public_url:
                                hist_entry['tiktok_url'] = tt_public_url
                            hist_entry['tiktok_privacy'] = tt_res.get('privacy_level', '')
                            hist_entry['tiktok_published_at'] = tt_pub_at
                            if sheets_tracker and sr:
                                sheets_tracker.update_social_status(sr, tt_status=sheet_tt_label, tt_url=tt_public_url or pub_id)
                            sync_article_social_posts_to_supabase(
                                settings,
                                s,
                                {
                                    'tiktok': {
                                        'url': tt_public_url or None,
                                        'status': 'published' if tt_public_url else 'inbox',
                                        'published_at': tt_pub_at,
                                    }
                                },
                            )
                            item_report['tiktok'] = tt_public_url or f"{used_tt_mode}:{pub_id}"
                            item_report['tiktok_mode'] = used_tt_mode
                            item_report['tiktok_caption'] = manifest['script']['tiktok_caption']
                            summary['published_tiktok'] += 1
                        except Exception as tt_err:
                            logger.error("❌ Erro ao publicar no TikTok (%s): %s", s, tt_err)
                            item_report['tiktok_error'] = str(tt_err)
                            summary['errors'] += 1

                history[s] = hist_entry
                save_social_history(history)

            except Exception as err:
                logger.error("❌ Erro ao gerar/publicar pacote social para '%s': %s", s, err, exc_info=True)
                item_report['error'] = str(err)
                summary['errors'] += 1

            summary['items'].append(item_report)
    finally:
        hoster.close()

    return summary
