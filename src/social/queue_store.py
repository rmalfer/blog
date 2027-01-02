"""
Persistência Híbrida e Sincronização da Fila de Curadoria Social
(Instagram, TikTok, YouTube Shorts e X.com).

Armazena o estado em 2 camadas simultâneas:
1. Arquivo local: `data/social/social_queue_state.json`
2. Cloud Bridge no Supabase: `public.sync_logs` (`source='social_queue_state'`)

Isso permite aprovar/rejeitar pautas pelo painel web (`/futuroadmin/social`) tanto
em localhost quanto na Vercel, e o `run_daily.bat` local respeita imediatamente o aval.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from ..pipeline_supabase import load_settings

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SOCIAL_DIR = BASE_DIR / 'data' / 'social'
QUEUE_STATE_FILE = SOCIAL_DIR / 'social_queue_state.json'
INTEL_STATE_FILE = BASE_DIR / 'data' / 'intelligence' / 'state.json'
SYNC_LOG_SOURCE = 'social_queue_state'


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_queue_state() -> Dict[str, Any]:
    return {
        'version': 1,
        'updated_at': _utc_now_iso(),
        'last_sync_at': None,
        'last_instagram_scan_at': None,
        'last_instagram_scan_error': None,
        'items': [],
    }


def _normalize_status(val: Any) -> str:
    s = str(val or '').strip().lower()
    if s in ('published', 'sim'):
        return 'published'
    if s in ('scheduled', 'agendado'):
        return 'scheduled'
    if s == 'inbox':
        return 'inbox'
    if s in ('private', 'privado'):
        return 'private'
    if s == 'error':
        return 'error'
    return 'pending'


def _is_done_status(status: str) -> bool:
    return status in ('published', 'scheduled', 'inbox', 'private')


def _load_intelligence_scores() -> Dict[str, Dict[str, Optional[float]]]:
    """Lê virality_score e quality_score do AI Content Intelligence (se existir localmente)."""
    scores: Dict[str, Dict[str, Optional[float]]] = {}
    if not INTEL_STATE_FILE.exists():
        return scores
    try:
        data = json.loads(INTEL_STATE_FILE.read_text(encoding='utf-8'))
        for audit in data.get('quality_audits') or []:
            slug = str(audit.get('slug') or '').strip()
            if not slug:
                continue
            cur = scores.get(slug) or {}
            v = audit.get('virality_score')
            q = audit.get('quality_score')
            if v is not None and (cur.get('virality_score') is None or float(v) > float(cur['virality_score'])):
                cur['virality_score'] = round(float(v), 1)
            if q is not None and (cur.get('quality_score') is None or float(q) > float(cur['quality_score'])):
                cur['quality_score'] = round(float(q), 1)
            scores[slug] = cur
    except Exception:
        pass
    return scores


class SocialQueueStore:
    """Gerencia a fila de curadoria social entre o painel web (Supabase) e os scripts locais."""

    def __init__(self, settings: Optional[Dict[str, Any]] = None, settings_path: Optional[str] = None):
        self.settings = settings or load_settings(settings_path)
        sup = self.settings.get('supabase', {})
        self.supabase_url = (sup.get('url') or '').rstrip('/')
        self.supabase_key = sup.get('service_role_key') or sup.get('publishable_key') or ''
        self.headers = {
            'apikey': self.supabase_key,
            'Authorization': f'Bearer {self.supabase_key}',
            'Content-Type': 'application/json',
        }
        SOCIAL_DIR.mkdir(parents=True, exist_ok=True)

    def _fetch_cloud_row(self) -> Optional[Dict[str, Any]]:
        if not self.supabase_url or not self.supabase_key:
            return None
        try:
            r = requests.get(
                f"{self.supabase_url}/rest/v1/sync_logs",
                params={
                    'select': 'id,details,started_at',
                    'source': f'eq.{SYNC_LOG_SOURCE}',
                    'order': 'started_at.desc',
                    'limit': '1',
                },
                headers=self.headers,
                timeout=12,
            )
            if r.ok:
                rows = r.json()
                if rows and isinstance(rows[0].get('details'), dict):
                    return rows[0]
        except Exception as e:
            logger.warning("Aviso ao ler fila social no Supabase: %s", e)
        return None

    def load_state(self) -> Dict[str, Any]:
        """Carrega e mescla estado local + nuvem, sempre preservando decisões mais recentes do painel web."""
        local_data: Optional[Dict[str, Any]] = None
        if QUEUE_STATE_FILE.exists():
            try:
                local_data = json.loads(QUEUE_STATE_FILE.read_text(encoding='utf-8'))
            except Exception as e:
                logger.warning("Erro ao ler social_queue_state.json local: %s", e)

        remote_row = self._fetch_cloud_row()
        remote_data = remote_row.get('details') if remote_row else None

        if remote_data and not local_data:
            chosen = remote_data
        elif local_data and not remote_data:
            chosen = local_data
        elif remote_data and local_data:
            chosen = self._merge_states(local_data, remote_data)
        else:
            chosen = _empty_queue_state()

        base = _empty_queue_state()
        base.update(chosen)
        if not isinstance(base.get('items'), list):
            base['items'] = []
        return base

    @staticmethod
    def _merge_states(local_data: Dict[str, Any], remote_data: Dict[str, Any]) -> Dict[str, Any]:
        """Mescla itens locais e remotos mantendo a decisão humana mais recente e os status publicados."""
        by_slug: Dict[str, Dict[str, Any]] = {}

        for src in (local_data.get('items') or []):
            if isinstance(src, dict) and src.get('slug'):
                by_slug[src['slug']] = dict(src)

        for rem in (remote_data.get('items') or []):
            if not isinstance(rem, dict) or not rem.get('slug'):
                continue
            slug = rem['slug']
            if slug not in by_slug:
                by_slug[slug] = dict(rem)
                continue

            loc = by_slug[slug]
            rem_dec_at = str(rem.get('decided_at') or rem.get('updated_at') or '')
            loc_dec_at = str(loc.get('decided_at') or loc.get('updated_at') or '')

            # Decisão humana mais recente vence (normalmente vinda do painel web na Vercel)
            if rem_dec_at >= loc_dec_at:
                loc['decision'] = rem.get('decision', loc.get('decision', 'pending'))
                loc['targets'] = dict(rem.get('targets') or loc.get('targets') or {})
                loc['priority'] = int(rem.get('priority', loc.get('priority', 0)) or 0)
                loc['decided_at'] = rem.get('decided_at') or loc.get('decided_at')
                loc['decided_by'] = rem.get('decided_by') or loc.get('decided_by')

            # Status já publicados nunca regridem para pending
            loc_st = dict(loc.get('statuses') or {})
            rem_st = dict(rem.get('statuses') or {})
            loc_urls = dict(loc.get('urls') or {})
            rem_urls = dict(rem.get('urls') or {})
            for plat in ('instagram', 'tiktok', 'youtube', 'x'):
                ls = _normalize_status(loc_st.get(plat))
                rs = _normalize_status(rem_st.get(plat))
                if _is_done_status(rs) and not _is_done_status(ls):
                    loc_st[plat] = rs
                else:
                    loc_st[plat] = ls
                if rem_urls.get(plat) and not loc_urls.get(plat):
                    loc_urls[plat] = rem_urls[plat]
            loc['statuses'] = loc_st
            loc['urls'] = loc_urls
            by_slug[slug] = loc

        merged = dict(local_data)
        merged['items'] = list(by_slug.values())
        merged['updated_at'] = max(
            str(local_data.get('updated_at') or ''),
            str(remote_data.get('updated_at') or ''),
        ) or _utc_now_iso()
        return merged

    def save_state(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Persiste localmente e atualiza a ponte na nuvem (Supabase sync_logs)."""
        state['updated_at'] = _utc_now_iso()
        items = state.get('items') or []

        # Ordena: prioridade desc -> data publicação desc
        items.sort(
            key=lambda it: (
                int(it.get('priority') or 0),
                str(it.get('published_at') or ''),
            ),
            reverse=True,
        )
        state['items'] = items

        QUEUE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        QUEUE_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')

        if self.supabase_url and self.supabase_key:
            try:
                now = state['updated_at']
                pending_count = sum(1 for i in items if i.get('decision') == 'pending')
                approved_count = sum(1 for i in items if i.get('decision') == 'approved')
                payload = {
                    'source': SYNC_LOG_SOURCE,
                    'started_at': now,
                    'finished_at': now,
                    'status': 'completed',
                    'total_read': len(items),
                    'total_published': approved_count,
                    'errors_count': 0,
                    'details': state,
                }
                existing = self._fetch_cloud_row()
                if existing and existing.get('id'):
                    r = requests.patch(
                        f"{self.supabase_url}/rest/v1/sync_logs?id=eq.{existing['id']}",
                        headers=self.headers,
                        json=payload,
                        timeout=15,
                    )
                else:
                    r = requests.post(
                        f"{self.supabase_url}/rest/v1/sync_logs",
                        headers=self.headers,
                        json=payload,
                        timeout=15,
                    )
                if not r.ok:
                    logger.warning("Aviso ao gravar fila social no Supabase (%s): %s", r.status_code, r.text[:240])
                else:
                    logger.info(
                        "☁️ Fila social sincronizada no Supabase (%d itens | %d pendentes | %d aprovados).",
                        len(items),
                        pending_count,
                        approved_count,
                    )
            except Exception as e:
                logger.warning("Aviso ao persistir fila social na nuvem: %s", e)

        return state

    def get_approved_map(self, source_origin: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Retorna um mapa slug -> item apenas para itens aprovados na fila."""
        state = self.load_state()
        out: Dict[str, Dict[str, Any]] = {}
        for item in state.get('items') or []:
            if not isinstance(item, dict) or not item.get('slug'):
                continue
            if item.get('decision') != 'approved':
                continue
            if source_origin and item.get('source_origin') != source_origin:
                continue
            out[item['slug']] = item
        return out

    def get_item_map(self) -> Dict[str, Dict[str, Any]]:
        """Retorna um mapa slug -> item com todos os itens da fila."""
        state = self.load_state()
        return {
            it['slug']: it
            for it in (state.get('items') or [])
            if isinstance(it, dict) and it.get('slug')
        }

    def sync_candidates(
        self,
        limit_articles: int = 65,
        limit_ig: int = 25,
        scan_instagram: bool = True,
    ) -> Dict[str, Any]:
        """
        Varre artigos do portal (Supabase) + Reels externos no Instagram (Meta/Muse) +
        histórico local (`social_history.json`) e atualiza a fila no Supabase sem publicar nada.
        """
        from .pipeline_social import (
            OUTPUT_DIR,
            fetch_supabase_articles,
            load_social_history,
        )
        from .instagram_sync import (
            _build_muse_slug,
            _extract_caption_parts,
            _find_history_match,
            _normalize_ig_url,
            fetch_instagram_reels,
        )
        from .oauth_helper import load_social_tokens

        state = self.load_state()
        existing_by_slug: Dict[str, Dict[str, Any]] = {
            it['slug']: dict(it)
            for it in (state.get('items') or [])
            if isinstance(it, dict) and it.get('slug')
        }

        history = load_social_history()
        intel_scores = _load_intelligence_scores()
        site_url = (
            self.settings.get('portal', {}).get('base_url')
            or self.settings.get('site', {}).get('url')
            or 'https://umfuturoproximo.com.br'
        ).rstrip('/')

        # 1. Artigos publicados do portal
        articles: List[Dict[str, Any]] = []
        try:
            articles = fetch_supabase_articles(
                settings=self.settings,
                include_drafts=False,
                limit=limit_articles,
            )
        except Exception as e:
            logger.warning("Aviso ao buscar artigos no Supabase para fila social: %s", e)

        portal_added = 0
        for art in articles:
            slug = str(art.get('slug') or '').strip()
            if not slug:
                continue
            hist = history.get(slug) or {}
            ig_st = _normalize_status(hist.get('instagram_status'))
            tt_st = _normalize_status(hist.get('tiktok_status'))
            yt_st = _normalize_status(hist.get('youtube_status'))
            x_st = _normalize_status(hist.get('x_status'))

            urls = {
                'instagram': hist.get('instagram_url') or '',
                'tiktok': hist.get('tiktok_url') or '',
                'youtube': hist.get('youtube_url') or '',
                'x': hist.get('x_url') or '',
            }
            statuses = {
                'instagram': ig_st,
                'tiktok': tt_st,
                'youtube': yt_st,
                'x': x_st,
            }

            has_mp4 = bool(hist.get('reel_mp4') and Path(hist['reel_mp4']).exists()) or (
                (OUTPUT_DIR / slug / 'reel_9x16.mp4').exists()
            )
            sc = intel_scores.get(slug) or {}

            prev = existing_by_slug.get(slug)
            if prev:
                # Atualiza metadados e status reais mantendo a decisão e targets do usuário
                prev['title'] = art.get('title') or prev.get('title') or slug
                prev['category_name'] = art.get('category_name') or prev.get('category_name') or 'Inteligência Artificial'
                prev['category_slug'] = art.get('category_slug') or prev.get('category_slug') or 'inteligencia-artificial'
                prev['published_at'] = art.get('published_at') or prev.get('published_at') or _utc_now_iso()
                prev['image_url'] = art.get('image_url') or prev.get('image_url') or ''
                prev['excerpt'] = (art.get('excerpt') or prev.get('excerpt') or '')[:260]
                prev['has_video_asset'] = has_mp4
                if sc.get('virality_score') is not None:
                    prev['virality_score'] = sc['virality_score']
                if sc.get('quality_score') is not None:
                    prev['quality_score'] = sc['quality_score']

                prev_st = prev.get('statuses') or {}
                prev_urls = prev.get('urls') or {}
                for plat in ('instagram', 'tiktok', 'youtube', 'x'):
                    if _is_done_status(statuses[plat]) or not _is_done_status(_normalize_status(prev_st.get(plat))):
                        prev_st[plat] = statuses[plat]
                    if urls[plat]:
                        prev_urls[plat] = urls[plat]
                prev['statuses'] = prev_st
                prev['urls'] = prev_urls
                prev['updated_at'] = _utc_now_iso()
                existing_by_slug[slug] = prev
            else:
                # Novo artigo do portal: entra como 'pending' (aguardando curadoria para vídeos)
                # com os 3 canais de vídeo + X prontos para seleção
                existing_by_slug[slug] = {
                    'slug': slug,
                    'title': art.get('title') or slug,
                    'source_origin': 'portal',
                    'category_name': art.get('category_name') or 'Inteligência Artificial',
                    'category_slug': art.get('category_slug') or 'inteligencia-artificial',
                    'published_at': art.get('published_at') or _utc_now_iso(),
                    'image_url': art.get('image_url') or '',
                    'article_url': f"{site_url}/noticia/{slug}",
                    'excerpt': (art.get('excerpt') or '')[:260],
                    'has_video_asset': has_mp4,
                    'virality_score': sc.get('virality_score'),
                    'quality_score': sc.get('quality_score'),
                    'decision': 'pending',
                    'priority': 0,
                    'targets': {
                        'instagram': not _is_done_status(ig_st),
                        'tiktok': not _is_done_status(tt_st),
                        'youtube': not _is_done_status(yt_st),
                        'x': not _is_done_status(x_st),
                    },
                    'statuses': statuses,
                    'urls': urls,
                    'decided_at': None,
                    'decided_by': None,
                    'updated_at': _utc_now_iso(),
                }
                portal_added += 1

        # 2. Reels externos do Instagram (Meta / Muse)
        muse_added = 0
        muse_scanned = 0
        if scan_instagram:
            tokens = load_social_tokens()
            ig_token = (tokens.get('instagram') or {}).get('access_token') or ''
            if ig_token:
                try:
                    reels = fetch_instagram_reels(limit=limit_ig)
                    muse_scanned = len(reels)
                    state['last_instagram_scan_at'] = _utc_now_iso()
                    state['last_instagram_scan_error'] = None

                    for media in reels:
                        mid = str(media.get('id') or '')
                        permalink = media.get('permalink') or ''
                        shortcode = _normalize_ig_url(permalink)
                        caption = media.get('caption') or ''
                        thumb = media.get('thumbnail_url') or ''
                        pub_at = media.get('timestamp') or _utc_now_iso()

                        matched_slug, is_portal = _find_history_match(mid, permalink, caption, history, articles)
                        if is_portal:
                            # Se pertence a um artigo do portal e temos permalink, garante que o artigo saiba que IG já foi publicado
                            if matched_slug and matched_slug in existing_by_slug:
                                existing_by_slug[matched_slug]['statuses']['instagram'] = 'published'
                                if permalink:
                                    existing_by_slug[matched_slug]['urls']['instagram'] = permalink
                            continue

                        parts = _extract_caption_parts(caption)
                        slug = matched_slug or _build_muse_slug(parts['title'], shortcode)
                        hist = history.get(slug) or {}

                        tt_st = _normalize_status(hist.get('tiktok_status'))
                        yt_st = _normalize_status(hist.get('youtube_status'))
                        x_st = _normalize_status(hist.get('x_status'))

                        statuses = {
                            'instagram': 'published',  # Já está publicado no Instagram!
                            'tiktok': tt_st,
                            'youtube': yt_st,
                            'x': x_st,
                        }
                        urls = {
                            'instagram': permalink or hist.get('instagram_url') or '',
                            'tiktok': hist.get('tiktok_url') or '',
                            'youtube': hist.get('youtube_url') or '',
                            'x': hist.get('x_url') or '',
                        }

                        prev = existing_by_slug.get(slug)
                        if prev:
                            prev['source_origin'] = 'muse'
                            prev['instagram_media_id'] = mid or prev.get('instagram_media_id') or ''
                            prev['instagram_url'] = permalink or prev.get('instagram_url') or ''
                            if thumb:
                                prev['image_url'] = thumb
                            if parts['title'] and not prev.get('title'):
                                prev['title'] = parts['title']
                            prev['excerpt'] = (parts['body'] or prev.get('excerpt') or '')[:260]
                            prev['statuses']['instagram'] = 'published'
                            for plat in ('tiktok', 'youtube', 'x'):
                                if _is_done_status(statuses[plat]):
                                    prev['statuses'][plat] = statuses[plat]
                                if urls[plat]:
                                    prev['urls'][plat] = urls[plat]
                            prev['urls']['instagram'] = urls['instagram']
                            prev['updated_at'] = _utc_now_iso()
                            existing_by_slug[slug] = prev
                        else:
                            # Novo vídeo do Instagram/Muse:
                            # Instagram já marcado como publicado; TikTok e YouTube já vêm pré-marcados
                            # aguardando apenas o aval do usuário no painel para sincronizar!
                            existing_by_slug[slug] = {
                                'slug': slug,
                                'title': parts['title'],
                                'source_origin': 'muse',
                                'category_name': 'Instagram / Muse',
                                'category_slug': 'muse',
                                'published_at': pub_at,
                                'image_url': thumb,
                                'article_url': f"{site_url}/links",
                                'instagram_media_id': mid,
                                'instagram_url': permalink,
                                'excerpt': (parts['body'] or '')[:260],
                                'has_video_asset': True,
                                'virality_score': None,
                                'quality_score': None,
                                'decision': 'pending',
                                'priority': 0,
                                'targets': {
                                    'instagram': False,
                                    'tiktok': not _is_done_status(tt_st),
                                    'youtube': not _is_done_status(yt_st),
                                    'x': not _is_done_status(x_st),
                                },
                                'statuses': statuses,
                                'urls': urls,
                                'decided_at': None,
                                'decided_by': None,
                                'updated_at': _utc_now_iso(),
                            }
                            muse_added += 1
                except Exception as e:
                    logger.warning("Aviso ao escanear Reels do Instagram para fila social: %s", e)
                    state['last_instagram_scan_error'] = str(e)

        # 3. Também inclui registros 'externo_muse' já existentes em social_history.json (caso mais antigos que limit_ig)
        for slug, hist in history.items():
            if not isinstance(hist, dict):
                continue
            if hist.get('source_origin') != 'externo_muse' and not slug.startswith('muse-'):
                continue
            if slug in existing_by_slug:
                # Atualiza status a partir do histórico
                it = existing_by_slug[slug]
                for plat, hkey, ukey in (
                    ('instagram', 'instagram_status', 'instagram_url'),
                    ('tiktok', 'tiktok_status', 'tiktok_url'),
                    ('youtube', 'youtube_status', 'youtube_url'),
                    ('x', 'x_status', 'x_url'),
                ):
                    st = _normalize_status(hist.get(hkey))
                    if _is_done_status(st):
                        it['statuses'][plat] = st
                    if hist.get(ukey):
                        it['urls'][plat] = hist[ukey]
                continue

            tt_st = _normalize_status(hist.get('tiktok_status'))
            yt_st = _normalize_status(hist.get('youtube_status'))
            x_st = _normalize_status(hist.get('x_status'))
            existing_by_slug[slug] = {
                'slug': slug,
                'title': str(hist.get('title') or slug).replace(' (Muse)', '').strip(),
                'source_origin': 'muse',
                'category_name': 'Instagram / Muse',
                'category_slug': 'muse',
                'published_at': hist.get('instagram_published_at') or hist.get('last_synced_at') or _utc_now_iso(),
                'image_url': '',
                'article_url': hist.get('article_url') or f"{site_url}/links",
                'instagram_media_id': hist.get('instagram_media_id') or '',
                'instagram_url': hist.get('instagram_url') or '',
                'excerpt': '',
                'has_video_asset': True,
                'virality_score': None,
                'quality_score': None,
                'decision': 'pending',
                'priority': 0,
                'targets': {
                    'instagram': False,
                    'tiktok': not _is_done_status(tt_st),
                    'youtube': not _is_done_status(yt_st),
                    'x': not _is_done_status(x_st),
                },
                'statuses': {
                    'instagram': 'published',
                    'tiktok': tt_st,
                    'youtube': yt_st,
                    'x': x_st,
                },
                'urls': {
                    'instagram': hist.get('instagram_url') or '',
                    'tiktok': hist.get('tiktok_url') or '',
                    'youtube': hist.get('youtube_url') or '',
                    'x': hist.get('x_url') or '',
                },
                'decided_at': None,
                'decided_by': None,
                'updated_at': _utc_now_iso(),
            }

        state['items'] = list(existing_by_slug.values())
        state['last_sync_at'] = _utc_now_iso()
        saved = self.save_state(state)

        return {
            'total_items': len(saved['items']),
            'portal_added': portal_added,
            'muse_added': muse_added,
            'muse_scanned': muse_scanned,
            'pending_count': sum(1 for i in saved['items'] if i.get('decision') == 'pending'),
            'approved_count': sum(1 for i in saved['items'] if i.get('decision') == 'approved'),
            'skipped_count': sum(1 for i in saved['items'] if i.get('decision') == 'skipped'),
            'last_instagram_scan_error': saved.get('last_instagram_scan_error'),
        }
