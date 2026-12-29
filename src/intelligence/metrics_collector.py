"""
Coletor Local de Métricas Próprias (100% Zero-Token).

Integra:
1. Portal Supabase (`articles` + cobertura multicanal + contagem de palavras/autoralidade).
2. Google Analytics 4 Data API (`google-analytics-data`, via `data/token_analytics.json`, sem tocar em `data/token.json`).
3. Google Search Console API (`webmasters v3`, cliques, impressões, CTR e posição média por URL e query).
4. Instagram Graph API v22.0 (`@umfuturoproximonews` — posts, likes, comments e Insights de Reels como views, reach,
   saves, shares, watch-through %, Views-to-Reach / Rewatch, Shares-to-Reach e Saves-to-Reach).
5. TikTok API v2 (`@umfuturoproximonews` / `umfuturoproximo.br` — Display API `video.list` + fallback público via `yt-dlp`).
"""

from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import requests

from ..social.media_builder import probe_video_info
from ..social.oauth_helper import load_social_tokens
from ..social.pipeline_social import load_social_history
from .store import BASE_DIR, utc_now_iso

logger = logging.getLogger(__name__)

ANALYTICS_TOKEN_FILE = BASE_DIR / 'data' / 'token_analytics.json'
CLIENT_SECRET_FILE = BASE_DIR / 'config' / 'client_secret.json'

ANALYTICS_SCOPES = [
    'https://www.googleapis.com/auth/analytics.readonly',
    'https://www.googleapis.com/auth/webmasters.readonly',
    'https://www.googleapis.com/auth/yt-analytics.readonly',
    'https://www.googleapis.com/auth/youtube.readonly',
]

UFP_SOCIAL_RE = re.compile(r'<!--\s*ufp-social:(\{[\s\S]*?\})\s*-->', re.I)
UFP_YOUTUBE_RE = re.compile(r'<!--\s*ufp-youtube:([^\s]+)\s*-->', re.I)

DAYS_PT = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
SLOTS_PT = [
    ('Manhã (06h–12h)', range(6, 12)),
    ('Tarde (12h–18h)', range(12, 18)),
    ('Noite (18h–23h)', range(18, 24)),
    ('Madrugada (00h–06h)', range(0, 6)),
]


def _strip_html_words(html: str) -> int:
    if not html:
        return 0
    clean = re.sub(r'<!--[\s\S]*?-->', ' ', html)
    clean = re.sub(r'<[^>]+>', ' ', clean)
    words = clean.split()
    return len(words)


def _extract_social_links(content: str) -> Tuple[Dict[str, Any], Optional[str]]:
    social: Dict[str, Any] = {}
    for m in UFP_SOCIAL_RE.finditer(content or ''):
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, dict):
                social.update(parsed)
        except Exception:
            pass
    yt_m = UFP_YOUTUBE_RE.search(content or '')
    yt_url = yt_m.group(1).strip() if yt_m else None
    return social, yt_url


def run_google_analytics_oauth() -> Path:
    """
    Executa fluxo OAuth2 isolado para GA4 + Search Console + YouTube Analytics,
    salvando em `data/token_analytics.json` (sem alterar `data/token.json` das planilhas!).
    """
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_SECRET_FILE.exists():
        raise FileNotFoundError(f"Arquivo OAuth não encontrado: {CLIENT_SECRET_FILE}")

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), ANALYTICS_SCOPES)
    creds = flow.run_local_server(port=0, prompt='consent')
    ANALYTICS_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    ANALYTICS_TOKEN_FILE.write_text(creds.to_json(), encoding='utf-8')
    return ANALYTICS_TOKEN_FILE


def _load_analytics_credentials():
    if not ANALYTICS_TOKEN_FILE.exists():
        return None
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(ANALYTICS_TOKEN_FILE), ANALYTICS_SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            ANALYTICS_TOKEN_FILE.write_text(creds.to_json(), encoding='utf-8')
        return creds if (creds and creds.valid) else None
    except Exception as e:
        logger.warning("Aviso ao carregar token_analytics.json: %s", e)
        return None


def collect_ga4_metrics(
    creds,
    property_id: str,
    days: int = 30,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Coleta views e tempo médio de leitura por `/noticia/<slug>` via GA4 Data API."""
    from google.analytics.data_v1beta import BetaAnalyticsDataClient
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest

    client = BetaAnalyticsDataClient(credentials=creds)
    prop = property_id if property_id.startswith('properties/') else f'properties/{property_id}'

    req = RunReportRequest(
        property=prop,
        dimensions=[Dimension(name='pagePath')],
        metrics=[
            Metric(name='screenPageViews'),
            Metric(name='activeUsers'),
            Metric(name='userEngagementDuration'),
        ],
        date_ranges=[DateRange(start_date=f'{days}daysAgo', end_date='today')],
        limit=1000,
    )
    resp = client.run_report(req)

    by_slug: Dict[str, Dict[str, Any]] = {}
    total_views = 0
    total_users = 0

    for row in resp.rows:
        path = row.dimension_values[0].value or ''
        views = int(float(row.metric_values[0].value or 0))
        users = int(float(row.metric_values[1].value or 0))
        eng_sec = float(row.metric_values[2].value or 0)
        total_views += views
        total_users += users

        if '/noticia/' in path:
            slug = path.split('/noticia/', 1)[1].strip('/').split('?')[0]
            if slug:
                cur = by_slug.setdefault(slug, {'views': 0, 'users': 0, 'eng_sec': 0.0})
                cur['views'] += views
                cur['users'] += users
                cur['eng_sec'] += eng_sec

    for slug, info in by_slug.items():
        u = max(1, info['users'])
        info['avg_engagement_sec'] = round(info['eng_sec'] / u, 1)

    return by_slug, {'ga4_total_views_30d': total_views, 'ga4_total_users_30d': total_users}


def collect_search_console_metrics(
    creds,
    site_url: str,
    days: int = 28,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Coleta cliques, impressões, CTR e posição média do Google Search Console."""
    from googleapiclient.discovery import build

    service = build('searchconsole', 'v1', credentials=creds)
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=days)

    candidates = [site_url.rstrip('/') + '/', f"sc-domain:{site_url.replace('https://', '').replace('http://', '').strip('/')}"]
    chosen_site = None
    sites_resp = service.sites().list().execute()
    available_sites = [s.get('siteUrl', '') for s in sites_resp.get('siteEntry', [])]
    for cand in candidates:
        if cand in available_sites:
            chosen_site = cand
            break
    if not chosen_site and available_sites:
        chosen_site = available_sites[0]
    if not chosen_site:
        raise RuntimeError("Nenhuma propriedade encontrada nesta conta do Google Search Console.")

    # 1. Por página (/noticia/<slug>)
    page_res = service.searchanalytics().query(
        siteUrl=chosen_site,
        body={
            'startDate': start_dt.isoformat(),
            'endDate': end_dt.isoformat(),
            'dimensions': ['page'],
            'rowLimit': 500,
        },
    ).execute()

    by_slug: Dict[str, Dict[str, Any]] = {}
    total_clicks = 0
    total_impr = 0
    for r in page_res.get('rows', []):
        page_url = r['keys'][0]
        clicks = int(r.get('clicks', 0))
        impr = int(r.get('impressions', 0))
        ctr = round(float(r.get('ctr', 0)) * 100, 2)
        pos = round(float(r.get('position', 0)), 1)
        total_clicks += clicks
        total_impr += impr
        if '/noticia/' in page_url:
            slug = page_url.split('/noticia/', 1)[1].strip('/').split('?')[0]
            if slug:
                by_slug[slug] = {
                    'clicks': clicks,
                    'impressions': impr,
                    'ctr': ctr,
                    'position': pos,
                }

    # 2. Top queries de busca
    query_res = service.searchanalytics().query(
        siteUrl=chosen_site,
        body={
            'startDate': start_dt.isoformat(),
            'endDate': end_dt.isoformat(),
            'dimensions': ['query'],
            'rowLimit': 40,
        },
    ).execute()
    top_queries = [
        {
            'query': r['keys'][0],
            'clicks': int(r.get('clicks', 0)),
            'impressions': int(r.get('impressions', 0)),
            'ctr': round(float(r.get('ctr', 0)) * 100, 2),
            'position': round(float(r.get('position', 0)), 1),
        }
        for r in query_res.get('rows', [])
    ]

    return by_slug, top_queries, {
        'gsc_site': chosen_site,
        'gsc_clicks_28d': total_clicks,
        'gsc_impressions_28d': total_impr,
    }


def _resolve_source_origin(slug: Optional[str], social_history: Dict[str, Any]) -> str:
    """Classifica corretamente posts como `portal_local` vs `externo_muse`, mesmo após salvos em social_history.json."""
    if not slug:
        return 'externo_muse'
    hist = (social_history or {}).get(slug) or {}
    if hist.get('source_origin') == 'externo_muse' or str(slug).startswith('muse-'):
        return 'externo_muse'
    return 'portal_local'


def _match_slug_from_social(
    permalink: str,
    caption: str,
    social_history: Dict[str, Any],
    articles: List[Dict[str, Any]],
) -> Tuple[Optional[str], Optional[float]]:
    """Associa um Reel/TikTok ao slug da notícia do portal e descobre a duração local do MP4 se existir."""
    clean_link = (permalink or '').rstrip('/')
    # 1. Match direto por permalink salvo em social_history.json
    for slug, h in (social_history or {}).items():
        ig_u = (h.get('instagram_url') or '').rstrip('/')
        if clean_link and ig_u and clean_link == ig_u:
            dur = None
            mp4 = h.get('reel_mp4')
            if mp4 and Path(mp4).exists():
                dur = probe_video_info(Path(mp4)).get('duration')
            return slug, dur

    # 2. Match por legenda/título gerado localmente em data/social/output/<slug>/ (evita falsos positivos em posts do Meta Muse)
    cap_lower = (caption or '').lower().strip()
    cap_first = cap_lower.splitlines()[0].strip() if cap_lower else ''
    for slug, h in (social_history or {}).items():
        if slug and slug in cap_lower:
            return slug, None
        slug_dir = BASE_DIR / 'data' / 'social' / 'output' / slug
        for cf in ('caption_instagram.txt', 'caption_tiktok.txt'):
            cpath = slug_dir / cf
            if cpath.exists():
                try:
                    local_first = cpath.read_text(encoding='utf-8', errors='replace').strip().splitlines()[0].strip().lower()
                    if len(local_first) >= 24 and (local_first[:28] in cap_first or cap_first[:28] in local_first):
                        dur = None
                        mp4 = h.get('reel_mp4')
                        if mp4 and Path(mp4).exists():
                            dur = probe_video_info(Path(mp4)).get('duration')
                        return slug, dur
                except Exception:
                    pass

    # 3. Match explícito apenas se a legenda citar a URL/slug exato da matéria no portal
    for art in articles:
        slug = art.get('slug') or ''
        if slug and f'/noticia/{slug}' in cap_lower:
            return slug, None
    return None, None


def _build_repurpose_suggestion(post: Dict[str, Any]) -> Optional[str]:
    """Gera recomendação estilo Buzzfy ('Por que reeditar / Nova abertura') com zero tokens."""
    views = post.get('views_count', 0)
    likes = post.get('likes_count', 0)
    saves = post.get('saves_count', 0)
    shares = post.get('shares_count', 0)
    wt = post.get('watch_through_pct', 0)

    if wt > 0 and wt < 35:
        return "Nova Abertura sugerida: retenção abaixo de 35% — antecipar o dado mais impactante para os primeiros 2,5s."
    if saves > 0 and post.get('saves_to_reach_pct', 0) >= 1.5:
        return "Alto poder Evergreen (Salvamentos): gerar versão Carrossel 4:5 com checklist técnico para o Feed."
    if shares > 0 and post.get('shares_to_reach_pct', 0) >= 1.2:
        return "Alto índice de DM Shares: criar parte 2 / Sticker de Resposta aprofundando a polêmica nos comentários."
    if views == 0 and likes == 0:
        return "Post recente ou sem escopo Insights: testar variação de gancho em pergunta no TikTok/Reels."
    return None


def collect_instagram_metrics(
    articles: List[Dict[str, Any]],
    social_history: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    tokens = load_social_tokens()
    ig = tokens.get('instagram', {})
    access_token = (ig.get('access_token') or '').strip()
    if not access_token:
        return [], {}, {
            'status': 'not_configured',
            'label': 'Instagram Graph API',
            'detail': 'Token não configurado em data/social_tokens.json.',
            'setup_hint': 'python main_social.py set-token --platform instagram --token SEU_TOKEN',
        }

    base_url = 'https://graph.instagram.com/v22.0' if access_token.startswith('IGA') else 'https://graph.facebook.com/v22.0'
    uid = (ig.get('ig_user_id') or '').strip() or 'me'

    try:
        prof_fields = 'user_id,id,username,name,account_type,media_count,followers_count' if 'graph.instagram.com' in base_url else 'id,username,name,followers_count,media_count'
        prof_res = requests.get(
            f"{base_url}/{'me' if 'graph.instagram.com' in base_url else uid}",
            params={'fields': prof_fields, 'access_token': access_token},
            timeout=15,
        )
        # Fallback caso followers_count não seja aceito em algum tipo de token IGA
        if not prof_res.ok and 'graph.instagram.com' in base_url:
            prof_res = requests.get(
                f"{base_url}/me",
                params={'fields': 'user_id,id,username,name,account_type,media_count', 'access_token': access_token},
                timeout=15,
            )
        prof_data = prof_res.json() if prof_res.ok else {}
        resolved_uid = str(prof_data.get('user_id') or prof_data.get('id') or uid)

        media_res = requests.get(
            f"{base_url}/{resolved_uid}/media",
            params={
                'fields': 'id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,thumbnail_url',
                'limit': 50,
                'access_token': access_token,
            },
            timeout=20,
        )
        media_res.raise_for_status()
        media_items = media_res.json().get('data', [])

        posts: List[Dict[str, Any]] = []
        insights_ok_any = False
        insights_perm_missing = False

        for m in media_items:
            mid = m['id']
            caption = m.get('caption') or ''
            title_line = caption.splitlines()[0].strip() if caption.strip() else f"Post Instagram {mid}"
            permalink = m.get('permalink') or ''
            likes = int(m.get('like_count') or 0)
            comments = int(m.get('comments_count') or 0)
            slug, duration_sec = _match_slug_from_social(permalink, caption, social_history, articles)

            views = 0
            reach = 0
            saves = 0
            shares = 0
            avg_watch_sec = 0.0
            has_insights = False

            media_prod = (m.get('media_product_type') or m.get('media_type') or '').upper()
            metric_sets = (
                [
                    'views,reach,saved,shares,total_interactions,ig_reels_avg_watch_time',
                    'views,reach,saved,shares,total_interactions',
                ]
                if ('REEL' in media_prod or media_prod == 'VIDEO')
                else ['views,reach,saved,shares,total_interactions']
            )
            ins_res = None
            for metric_str in metric_sets:
                ins_res = requests.get(
                    f"{base_url}/{mid}/insights",
                    params={
                        'metric': metric_str,
                        'access_token': access_token,
                    },
                    timeout=12,
                )
                if ins_res.ok:
                    break
            if ins_res is not None and ins_res.ok:
                has_insights = True
                insights_ok_any = True
                for entry in ins_res.json().get('data', []):
                    mname = entry.get('name')
                    val = ((entry.get('values') or [{}])[0]).get('value') or 0
                    if mname == 'views':
                        views = int(val)
                    elif mname == 'reach':
                        reach = int(val)
                    elif mname == 'saved':
                        saves = int(val)
                    elif mname == 'shares':
                        shares = int(val)
                    elif mname == 'ig_reels_avg_watch_time':
                        # Meta retorna ig_reels_avg_watch_time em milissegundos
                        avg_watch_sec = round(float(val) / 1000.0, 2) if float(val) > 200 else round(float(val), 2)
            elif ins_res is not None and ins_res.status_code in (400, 403):
                insights_perm_missing = True

            denom = reach if reach > 0 else (views if views > 0 else 0)
            interactions = likes + comments + saves + shares
            er_pct = round((interactions / denom) * 100, 2) if denom > 0 else 0.0
            rewatch = round(views / reach, 2) if (views > 0 and reach > 0) else 0.0
            shares_to_reach = round((shares / reach) * 100, 2) if reach > 0 else 0.0
            saves_to_reach = round((saves / reach) * 100, 2) if reach > 0 else 0.0
            watch_through = round((avg_watch_sec / duration_sec) * 100, 1) if (avg_watch_sec > 0 and duration_sec and duration_sec > 0) else 0.0

            post_obj = {
                'id': mid,
                'platform': 'instagram',
                'source_origin': _resolve_source_origin(slug, social_history),
                'slug': slug,
                'title': title_line[:140],
                'permalink': permalink,
                'media_type': m.get('media_product_type') or m.get('media_type') or 'REELS',
                'published_at': m.get('timestamp'),
                'duration_seconds': round(duration_sec, 1) if duration_sec else None,
                'views_count': views,
                'reach_count': reach,
                'likes_count': likes,
                'comments_count': comments,
                'shares_count': shares,
                'saves_count': saves,
                'avg_watch_time_sec': avg_watch_sec,
                'watch_through_pct': min(100.0, watch_through),
                'rewatch_ratio': rewatch,
                'shares_to_reach_pct': shares_to_reach,
                'saves_to_reach_pct': saves_to_reach,
                'engagement_rate_pct': er_pct,
                'insights_available': has_insights,
            }
            post_obj['repurpose_suggestion'] = _build_repurpose_suggestion(post_obj)
            posts.append(post_obj)

        health = {
            'status': 'connected' if insights_ok_any else 'partial',
            'label': f"Instagram @{prof_data.get('username') or 'umfuturoproximonews'}",
            'detail': (
                f"{len(posts)} publicações sincronizadas com Insights completos."
                if insights_ok_any
                else f"{len(posts)} publicações sincronizadas (curtidas/comentários ativos; adicione o escopo 'instagram_business_manage_insights' ao token Meta para liberar Alcance, Salvamentos, Shares e Retenção)."
            ),
            'setup_hint': None if insights_ok_any else "No painel Meta Developers -> Instagram API -> marque 'instagram_business_manage_insights' ao gerar o token.",
        }
        summary = {
            'ig_username': prof_data.get('username') or 'umfuturoproximonews',
            'ig_followers': prof_data.get('followers_count'),
            'ig_media_count': prof_data.get('media_count') or len(posts),
            'ig_likes_total': sum(p['likes_count'] for p in posts),
            'ig_comments_total': sum(p['comments_count'] for p in posts),
            'ig_views_total': sum(p['views_count'] for p in posts),
            'ig_reach_total': sum(p['reach_count'] for p in posts),
            'ig_saves_total': sum(p['saves_count'] for p in posts),
            'ig_shares_total': sum(p['shares_count'] for p in posts),
        }
        return posts, summary, health
    except Exception as e:
        logger.warning("Erro ao coletar métricas do Instagram: %s", e)
        return [], {}, {
            'status': 'error',
            'label': 'Instagram Graph API',
            'detail': str(e)[:200],
        }


def collect_tiktok_metrics(
    social_history: Dict[str, Any],
    articles: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Coleta vídeos do TikTok via Display API v2 (`video.list`) ou fallback local via histórico + yt-dlp."""
    from ..social.oauth_helper import update_platform_tokens
    from ..social.tiktok_publisher import TikTokPublisher

    tokens = load_social_tokens()
    tt = tokens.get('tiktok', {})
    pub = TikTokPublisher(
        client_key=tt.get('client_key', ''),
        client_secret=tt.get('client_secret', ''),
        access_token=tt.get('access_token', ''),
        refresh_token=tt.get('refresh_token', ''),
        expires_at=float(tt.get('expires_at') or 0.0),
        on_token_refreshed=lambda updated: update_platform_tokens('tiktok', updated),
    )
    if not pub.is_configured():
        return [], {}, {
            'status': 'not_configured',
            'label': 'TikTok API v2',
            'detail': 'Credenciais OAuth do TikTok não configuradas.',
        }

    posts: List[Dict[str, Any]] = []
    scopes = str(tt.get('scope') or '')
    has_video_list_scope = 'video.list' in scopes

    try:
        token = pub.ensure_valid_token()
        uinfo = pub.get_user_info()
        cinfo = pub.query_creator_info()
        handle = cinfo.get('creator_username') or cinfo.get('creator_nickname') or uinfo.get('username') or 'umfuturoproximonews'

        if has_video_list_scope:
            res = requests.post(
                'https://open.tiktokapis.com/v2/video/list/',
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                params={'fields': 'id,title,video_description,duration,create_time,share_url,view_count,like_count,comment_count,share_count'},
                json={'max_count': 20},
                timeout=15,
            )
            if res.ok:
                vids = (res.json().get('data') or {}).get('videos') or []
                for v in vids:
                    views = int(v.get('view_count') or 0)
                    likes = int(v.get('like_count') or 0)
                    cmts = int(v.get('comment_count') or 0)
                    shares = int(v.get('share_count') or 0)
                    er = round(((likes + cmts + shares) / views) * 100, 2) if views > 0 else 0.0
                    dt_iso = datetime.fromtimestamp(int(v['create_time']), tz=timezone.utc).isoformat() if v.get('create_time') else None
                    posts.append({
                        'id': str(v.get('id')),
                        'platform': 'tiktok',
                        'slug': None,
                        'title': (v.get('title') or v.get('video_description') or 'Vídeo TikTok')[:140],
                        'permalink': v.get('share_url') or '',
                        'media_type': 'TIKTOK_VIDEO',
                        'published_at': dt_iso,
                        'duration_seconds': v.get('duration'),
                        'views_count': views,
                        'reach_count': views,
                        'likes_count': likes,
                        'comments_count': cmts,
                        'shares_count': shares,
                        'saves_count': 0,
                        'avg_watch_time_sec': 0.0,
                        'watch_through_pct': 0.0,
                        'rewatch_ratio': 0.0,
                        'shares_to_reach_pct': round((shares / views) * 100, 2) if views > 0 else 0.0,
                        'saves_to_reach_pct': 0.0,
                        'engagement_rate_pct': er,
                        'insights_available': True,
                        'repurpose_suggestion': None,
                    })

        # Fallback zero-token via yt-dlp nos vídeos públicos de @umfuturoproximonews (não exige aprovação Production/Display API!)
        used_ytdlp = False
        if not posts:
            public_handle = 'umfuturoproximonews'
            try:
                import yt_dlp

                opts = {
                    'extract_flat': True,
                    'playlistend': 25,
                    'skip_download': True,
                    'quiet': True,
                    'no_warnings': True,
                    'ignoreerrors': True,
                }
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(f'https://www.tiktok.com/@{public_handle}', download=False)
                entries = (info or {}).get('entries') or []
                for e in entries:
                    if not e:
                        continue
                    views = int(e.get('view_count') or 0)
                    likes = int(e.get('like_count') or 0)
                    cmts = int(e.get('comment_count') or 0)
                    shares = int(e.get('repost_count') or 0)
                    er = round(((likes + cmts + shares) / views) * 100, 2) if views > 0 else 0.0
                    ts = e.get('timestamp')
                    dt_iso = datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat() if ts else None
                    vid_id = str(e.get('id') or '')
                    permalink = e.get('url') or e.get('webpage_url') or (
                        f'https://www.tiktok.com/@{public_handle}/video/{vid_id}' if vid_id else f'https://www.tiktok.com/@{public_handle}'
                    )
                    tt_title = (e.get('title') or e.get('description') or 'Vídeo TikTok')[:140]
                    matched_slug, _ = _match_slug_from_social(permalink, tt_title, social_history, articles or [])
                    posts.append({
                        'id': vid_id or f'tt-{len(posts)}',
                        'platform': 'tiktok',
                        'source_origin': _resolve_source_origin(matched_slug, social_history),
                        'slug': matched_slug,
                        'title': tt_title,
                        'permalink': permalink,
                        'media_type': 'TIKTOK_PUBLIC',
                        'published_at': dt_iso,
                        'duration_seconds': e.get('duration'),
                        'views_count': views,
                        'reach_count': views,
                        'likes_count': likes,
                        'comments_count': cmts,
                        'shares_count': shares,
                        'saves_count': 0,
                        'avg_watch_time_sec': 0.0,
                        'watch_through_pct': 0.0,
                        'rewatch_ratio': 0.0,
                        'shares_to_reach_pct': round((shares / views) * 100, 2) if views > 0 else 0.0,
                        'saves_to_reach_pct': 0.0,
                        'engagement_rate_pct': er,
                        'insights_available': True,
                        'repurpose_suggestion': (
                            'Ótima tração inicial no TikTok! Aproveite a mesma abertura curta (19-22s) nos próximos temas.'
                            if views >= 150
                            else None
                        ),
                    })
                if posts:
                    used_ytdlp = True
                    handle = f'@{public_handle}'
            except Exception as yt_err:
                logger.debug("Fallback yt-dlp TikTok aviso: %s", yt_err)

        # Complementa com envios registrados em social_history.json caso não haja vídeos públicos ainda
        if not posts and social_history:
            for slug, h in social_history.items():
                if h.get('tiktok_status') in ('published', 'inbox', 'Sim', 'Inbox'):
                    dur = None
                    if h.get('reel_mp4') and Path(h['reel_mp4']).exists():
                        dur = probe_video_info(Path(h['reel_mp4'])).get('duration')
                    posts.append({
                        'id': h.get('tiktok_publish_id') or f'tt-{slug}',
                        'platform': 'tiktok',
                        'source_origin': _resolve_source_origin(slug, social_history),
                        'slug': slug,
                        'title': h.get('title') or slug,
                        'permalink': f'https://www.tiktok.com/@{handle}',
                        'media_type': f"TIKTOK ({h.get('tiktok_status')})",
                        'published_at': h.get('tiktok_published_at') or h.get('last_generated_at'),
                        'duration_seconds': round(dur, 1) if dur else None,
                        'views_count': 0,
                        'reach_count': 0,
                        'likes_count': 0,
                        'comments_count': 0,
                        'shares_count': 0,
                        'saves_count': 0,
                        'avg_watch_time_sec': 0.0,
                        'watch_through_pct': 0.0,
                        'rewatch_ratio': 0.0,
                        'shares_to_reach_pct': 0.0,
                        'saves_to_reach_pct': 0.0,
                        'engagement_rate_pct': 0.0,
                        'insights_available': False,
                        'repurpose_suggestion': 'Habilite o escopo Display API (video.list) no TikTok Developers para puxar views/shares automáticos.',
                    })

        health = {
            'status': 'connected' if (has_video_list_scope or used_ytdlp) else 'partial',
            'label': f"TikTok ({handle})",
            'detail': (
                f"{len(posts)} vídeos sincronizados via TikTok Display API."
                if has_video_list_scope
                else (
                    f"{len(posts)} vídeos públicos sincronizados via yt-dlp local ({sum(p['views_count'] for p in posts)} views, {sum(p['likes_count'] for p in posts)} likes) + envio Sandbox ativo."
                    if used_ytdlp
                    else f"Publicação ativa ({len(posts)} envios rastreados)."
                )
            ),
            'setup_hint': None if (has_video_list_scope or used_ytdlp) else 'Opcional: adicione Display API em + Add products no TikTok Sandbox.',
        }
        return posts, {
            'tiktok_handle': handle,
            'tiktok_tracked_videos': len(posts),
            'tiktok_views_total': sum(p['views_count'] for p in posts),
            'tiktok_likes_total': sum(p['likes_count'] for p in posts),
        }, health
    except Exception as e:
        logger.warning("Erro ao coletar TikTok: %s", e)
        return [], {}, {'status': 'error', 'label': 'TikTok API v2', 'detail': str(e)[:200]}


def _fetch_youtube_analytics_retention(creds, days: int = 90) -> Dict[str, Dict[str, Any]]:
    """
    Consulta a YouTube Analytics API v2 (`yt-analytics.readonly`) para obter retenção real
    por vídeo (`averageViewDuration`, `averageViewPercentage`, `shares`, `subscribersGained`).
    """
    if not creds:
        return {}
    try:
        from googleapiclient.discovery import build

        yt_an = build('youtubeAnalytics', 'v2', credentials=creds, cache_discovery=False)
        end_dt = datetime.now().date()
        start_dt = end_dt - timedelta(days=days)
        resp = yt_an.reports().query(
            ids='channel==MINE',
            startDate=start_dt.isoformat(),
            endDate=end_dt.isoformat(),
            metrics='views,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained',
            dimensions='video',
            maxResults=200,
            sort='-views',
        ).execute()

        headers = [h.get('name', '') for h in (resp.get('columnHeaders') or [])]
        by_video: Dict[str, Dict[str, Any]] = {}
        for row in (resp.get('rows') or []):
            rec = dict(zip(headers, row))
            vid = str(rec.get('video') or '').strip()
            if not vid:
                continue
            by_video[vid] = {
                'views': int(float(rec.get('views') or 0)),
                'avg_watch_time_sec': round(float(rec.get('averageViewDuration') or 0.0), 1),
                'watch_through_pct': round(float(rec.get('averageViewPercentage') or 0.0), 1),
                'likes': int(float(rec.get('likes') or 0)),
                'comments': int(float(rec.get('comments') or 0)),
                'shares': int(float(rec.get('shares') or 0)),
                'subscribers_gained': int(float(rec.get('subscribersGained') or 0)),
            }
        return by_video
    except Exception as e:
        logger.debug("YouTube Analytics API v2 indisponível ou sem escopo: %s", e)
        return {}


def collect_youtube_metrics(
    channel_url: str,
    articles: List[Dict[str, Any]],
    social_history: Optional[Dict[str, Any]] = None,
    analytics_creds=None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Coleta vídeos e Shorts do canal próprio do YouTube via yt-dlp + retenção 48h via YouTube Analytics API v2."""
    clean_base = (channel_url or '').strip().rstrip('/')
    if not clean_base:
        return [], {}, {
            'status': 'not_configured',
            'label': 'YouTube',
            'detail': 'URL do canal YouTube não configurada.',
        }

    handle = clean_base.split('/')[-1] if '/' in clean_base else clean_base
    posts: List[Dict[str, Any]] = []
    seen_ids = set()
    subscribers: Optional[int] = None
    yt_retention_by_id = _fetch_youtube_analytics_retention(analytics_creds) if analytics_creds else {}
    has_yt_analytics = bool(yt_retention_by_id)

    try:
        import yt_dlp

        flat_opts = {
            'extract_flat': True,
            'playlistend': 20,
            'skip_download': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
        }
        detail_opts = {
            'skip_download': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
        }

        for tab in ('videos', 'shorts'):
            tab_url = f"{clean_base}/{tab}"
            try:
                with yt_dlp.YoutubeDL(flat_opts) as ydl:
                    info = ydl.extract_info(tab_url, download=False)
            except Exception:
                continue
            if not info:
                continue
            if info.get('channel_follower_count') is not None:
                subscribers = int(info['channel_follower_count'])

            for entry in (info.get('entries') or [])[:15]:
                if not entry:
                    continue
                vid_id = str(entry.get('id') or '')
                if not vid_id or vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)

                vid_url = f"https://www.youtube.com/shorts/{vid_id}" if tab == 'shorts' else f"https://www.youtube.com/watch?v={vid_id}"
                title = entry.get('title') or 'Vídeo YouTube'
                views = int(entry.get('view_count') or 0)
                likes = int(entry.get('like_count') or 0)
                cmts = int(entry.get('comment_count') or 0)
                dur = entry.get('duration')
                pub_iso = None

                # Busca likes, comentários e data de publicação (rápido para os vídeos do próprio canal)
                try:
                    with yt_dlp.YoutubeDL(detail_opts) as dydl:
                        d = dydl.extract_info(vid_url, download=False)
                    if d:
                        title = d.get('title') or title
                        views = int(d.get('view_count') or views)
                        likes = int(d.get('like_count') or likes)
                        cmts = int(d.get('comment_count') or cmts)
                        dur = d.get('duration') or dur
                        if d.get('channel_follower_count') is not None:
                            subscribers = int(d['channel_follower_count'])
                        up = str(d.get('upload_date') or '')
                        if len(up) == 8 and up.isdigit():
                            pub_iso = datetime.strptime(up, '%Y%m%d').replace(tzinfo=timezone.utc).isoformat()
                except Exception:
                    pass

                er = round(((likes + cmts) / views) * 100, 2) if views > 0 else 0.0
                matched_slug = None
                for h_slug, h_val in (social_history or {}).items():
                    if isinstance(h_val, dict) and vid_id and (
                        h_val.get('youtube_video_id') == vid_id or vid_id in (h_val.get('youtube_url') or '')
                    ):
                        matched_slug = h_slug
                        break
                if not matched_slug:
                    for a in articles:
                        if vid_id and vid_id in (a.get('content') or ''):
                            matched_slug = a.get('slug')
                            break

                is_short = tab == 'shorts' or (dur is not None and dur <= 65)
                an_rec = yt_retention_by_id.get(vid_id) or {}
                avg_watch = float(an_rec.get('avg_watch_time_sec') or 0.0)
                wt_pct = float(an_rec.get('watch_through_pct') or 0.0)
                yt_shares = int(an_rec.get('shares') or 0)
                if an_rec.get('views', 0) > views:
                    views = int(an_rec['views'])

                repurpose_msg = None
                if not is_short:
                    repurpose_msg = f"Recortar destaque de 25s para Reels/TikTok: python main_social.py generate --mode clip --video-url \"{vid_url}\""
                elif wt_pct > 0:
                    if wt_pct >= 90.0:
                        repurpose_msg = f"Retenção 48h excelente ({wt_pct:.0f}% vistos): replicar estilo de abertura e tema!"
                    elif wt_pct < 65.0:
                        repurpose_msg = f"Retenção 48h baixa ({wt_pct:.0f}%): revisar Frame 0, gancho nos primeiros 2s e CTA final."

                posts.append({
                    'id': vid_id,
                    'platform': 'youtube',
                    'source_origin': _resolve_source_origin(matched_slug, social_history),
                    'slug': matched_slug,
                    'title': title[:140],
                    'permalink': vid_url,
                    'media_type': 'YOUTUBE_SHORT' if is_short else 'YOUTUBE_VIDEO',
                    'published_at': pub_iso,
                    'duration_seconds': round(float(dur), 1) if dur else None,
                    'views_count': views,
                    'reach_count': views,
                    'likes_count': likes,
                    'comments_count': cmts,
                    'shares_count': yt_shares,
                    'saves_count': 0,
                    'avg_watch_time_sec': avg_watch,
                    'watch_through_pct': round(wt_pct, 1),
                    'rewatch_ratio': round(wt_pct / 100.0, 2) if wt_pct > 100.0 else 0.0,
                    'shares_to_reach_pct': round((yt_shares / views) * 100, 2) if views > 0 and yt_shares > 0 else 0.0,
                    'saves_to_reach_pct': 0.0,
                    'engagement_rate_pct': er,
                    'insights_available': True,
                    'repurpose_suggestion': repurpose_msg,
                })

        total_views = sum(p['views_count'] for p in posts)
        total_likes = sum(p['likes_count'] for p in posts)
        subs_txt = f" • {subscribers} inscritos" if subscribers is not None else ""
        an_txt = " + Retenção 48h (YouTube Analytics API v2)" if has_yt_analytics else ""
        shorts_with_ret = [p['watch_through_pct'] for p in posts if p['media_type'] == 'YOUTUBE_SHORT' and p['watch_through_pct'] > 0]
        avg_shorts_ret = round(sum(shorts_with_ret) / len(shorts_with_ret), 1) if shorts_with_ret else 0.0
        health = {
            'status': 'connected',
            'label': f"YouTube ({handle})",
            'detail': f"{len(posts)} vídeos sincronizados ({total_views} views, {total_likes} likes{subs_txt}){an_txt}.",
            'setup_hint': None if has_yt_analytics else "Execute `python main_intelligence.py auth-google` com a conta do canal YouTube para liberar retenção 48h (% assistido).",
        }
        return posts, {
            'youtube_handle': handle,
            'youtube_subscribers': subscribers,
            'youtube_videos_count': len(posts),
            'youtube_views_total': total_views,
            'youtube_likes_total': total_likes,
            'youtube_shorts_avg_retention_pct': avg_shorts_ret,
        }, health
    except Exception as e:
        logger.warning("Erro ao coletar YouTube (%s): %s", clean_base, e)
        return [], {}, {'status': 'error', 'label': f'YouTube ({handle})', 'detail': str(e)[:200]}


def _compute_timing_heatmap(
    portal_articles: List[Dict[str, Any]],
    social_posts: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Mapa Dia da Semana × Faixa Horária inspirado na aba Timing do Buzzfy."""
    buckets: Dict[Tuple[str, str], List[float]] = {
        (d, s[0]): [] for d in DAYS_PT for s in SLOTS_PT
    }

    for p in social_posts:
        ts = p.get('published_at')
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone()
            day = DAYS_PT[dt.weekday()]
            slot_name = next((s[0] for s in SLOTS_PT if dt.hour in s[1]), SLOTS_PT[0][0])
            weight = float(p.get('views_count') or 0) + (float(p.get('likes_count') or 0) * 15) + (float(p.get('shares_count') or 0) * 35) + 10.0
            buckets[(day, slot_name)].append(weight)
        except Exception:
            pass

    for a in portal_articles:
        if a.get('status') != 'published' or not a.get('published_at'):
            continue
        try:
            dt = datetime.fromisoformat(str(a['published_at']).replace('Z', '+00:00')).astimezone()
            day = DAYS_PT[dt.weekday()]
            slot_name = next((s[0] for s in SLOTS_PT if dt.hour in s[1]), SLOTS_PT[0][0])
            weight = float(a.get('views_count') or 0) + (float(a.get('gsc_clicks') or 0) * 10) + 5.0
            buckets[(day, slot_name)].append(weight)
        except Exception:
            pass

    max_avg = max((sum(v) / len(v) for v in buckets.values() if v), default=1.0)
    heatmap = []
    for d in DAYS_PT:
        for s_name, _ in SLOTS_PT:
            vals = buckets[(d, s_name)]
            avg = (sum(vals) / len(vals)) if vals else 0.0
            norm_score = round((avg / max_avg) * 100, 1) if max_avg > 0 and vals else 0.0
            heatmap.append({
                'day': d,
                'slot': s_name,
                'score': norm_score,
                'posts_count': len(vals),
            })
    return heatmap


def run_own_metrics_collection(settings: Dict[str, Any], store) -> Dict[str, Any]:
    """Executa a coleta consolidada de todas as métricas próprias com zero consumo de tokens."""
    articles = store.fetch_portal_articles(include_drafts=True, limit=600)
    social_history = load_social_history()

    integration_health: Dict[str, Any] = {
        'supabase': {
            'status': 'connected',
            'label': 'Supabase PostgreSQL',
            'detail': f"{len(articles)} matérias sincronizadas ({'Tabelas dedicadas ativas' if store.has_dedicated_tables() else 'Cloud Bridge sync_logs ativo'}).",
        }
    }

    # 1. Google Analytics 4 + Search Console (se token_analytics.json existir)
    creds = _load_analytics_credentials()
    ga4_by_slug: Dict[str, Dict[str, Any]] = {}
    ga4_summary: Dict[str, Any] = {}
    gsc_by_slug: Dict[str, Dict[str, Any]] = {}
    gsc_queries: List[Dict[str, Any]] = []
    gsc_summary: Dict[str, Any] = {}

    intel_cfg = settings.get('intelligence', {}) if isinstance(settings, dict) else {}
    ga4_prop = str(intel_cfg.get('ga4_property_id') or '').strip()
    site_url = settings.get('portal', {}).get('base_url', 'https://umfuturoproximo.com.br')

    if creds and ga4_prop:
        try:
            ga4_by_slug, ga4_summary = collect_ga4_metrics(creds, ga4_prop)
            integration_health['ga4'] = {
                'status': 'connected',
                'label': f'Google Analytics 4 ({ga4_prop})',
                'detail': f"{ga4_summary.get('ga4_total_views_30d', 0)} pageviews nos últimos 30 dias.",
            }
        except Exception as e:
            integration_health['ga4'] = {'status': 'error', 'label': 'Google Analytics 4', 'detail': str(e)[:180]}
    else:
        integration_health['ga4'] = {
            'status': 'not_configured',
            'label': 'Google Analytics 4 (G-KX51DSGRWD)',
            'detail': 'Pronto para conectar sem gastar tokens (requer Property ID numérico do GA4 + login Google Analytics somente-leitura).',
            'setup_hint': 'python main_intelligence.py auth-google --ga4-property-id SEU_PROPERTY_ID',
        }

    if creds:
        try:
            gsc_by_slug, gsc_queries, gsc_summary = collect_search_console_metrics(creds, site_url)
            integration_health['gsc'] = {
                'status': 'connected',
                'label': 'Google Search Console',
                'detail': f"{gsc_summary.get('gsc_clicks_28d', 0)} cliques e {gsc_summary.get('gsc_impressions_28d', 0)} impressões (28d).",
            }
        except Exception as e:
            integration_health['gsc'] = {'status': 'error', 'label': 'Google Search Console', 'detail': str(e)[:180]}
    else:
        integration_health['gsc'] = {
            'status': 'not_configured',
            'label': 'Google Search Console',
            'detail': 'Autentique com auth-google para liberar cliques, impressões, CTR e posição no Google por matéria.',
            'setup_hint': 'python main_intelligence.py auth-google',
        }

    # 2. Instagram, TikTok & YouTube
    ig_posts, ig_summary, ig_health = collect_instagram_metrics(articles, social_history)
    tt_posts, tt_summary, tt_health = collect_tiktok_metrics(social_history, articles=articles)
    yt_channel_url = str(intel_cfg.get('youtube_channel_url') or 'https://www.youtube.com/@umfuturoproximonewsletter').strip()
    yt_posts, yt_summary, yt_health = collect_youtube_metrics(yt_channel_url, articles, social_history, analytics_creds=creds)

    # Garante que se o yt-dlp sofrer rate-limit temporário no TikTok, preserva métricas públicas já coletadas no cache
    prev_state = store.load_state()
    prev_tt = [p for p in (prev_state.get('own_metrics') or {}).get('social_posts', []) if p.get('platform') == 'tiktok' and p.get('views_count', 0) > 0]
    if prev_tt and all(p.get('views_count', 0) == 0 for p in tt_posts):
        tt_posts = prev_tt
        tt_health = {
            'status': 'connected',
            'label': 'TikTok (@umfuturoproximonews)',
            'detail': f"{len(tt_posts)} vídeos públicos mantidos do último snapshot ({sum(p['views_count'] for p in tt_posts)} views, {sum(p['likes_count'] for p in tt_posts)} likes).",
        }
        tt_summary = {
            'tiktok_handle': '@umfuturoproximonews',
            'tiktok_tracked_videos': len(tt_posts),
            'tiktok_views_total': sum(p['views_count'] for p in tt_posts),
            'tiktok_likes_total': sum(p['likes_count'] for p in tt_posts),
        }

    integration_health['instagram'] = ig_health
    integration_health['tiktok'] = tt_health
    integration_health['youtube'] = yt_health

    # 2b. X.com (@umfuturoproximo) — rastreio de publicação (sem consumo de créditos da API)
    x_posts: List[Dict[str, Any]] = []
    seen_x_urls = set()
    for art in articles:
        slug = art.get('slug') or ''
        emb_s, _ = _extract_social_links(art.get('content') or '')
        hist = social_history.get(slug) or {}
        x_entry = emb_s.get('x') if isinstance(emb_s.get('x'), dict) else {}
        x_url = (x_entry.get('url') or hist.get('x_url') or '').strip()
        if x_url and x_url not in seen_x_urls:
            seen_x_urls.add(x_url)
            x_posts.append({
                'id': hist.get('x_tweet_id') or f'x-{slug}',
                'platform': 'x',
                'source_origin': 'portal_local',
                'slug': slug,
                'title': (art.get('title') or slug)[:140],
                'permalink': x_url,
                'media_type': 'X_POST',
                'published_at': x_entry.get('published_at') or hist.get('x_published_at') or art.get('published_at'),
                'duration_seconds': None,
                'views_count': 0,
                'reach_count': 0,
                'likes_count': 0,
                'comments_count': 0,
                'shares_count': 0,
                'saves_count': 0,
                'avg_watch_time_sec': 0.0,
                'watch_through_pct': 0.0,
                'rewatch_ratio': 0.0,
                'shares_to_reach_pct': 0.0,
                'saves_to_reach_pct': 0.0,
                'engagement_rate_pct': 0.0,
                'insights_available': False,
                'repurpose_suggestion': 'Publicado no X (@umfuturoproximo) — métricas indisponíveis no plano sem créditos API.',
            })

    x_auto_pub = bool((settings.get('social') or {}).get('x_auto_publish', False)) if isinstance(settings, dict) else False
    integration_health['x'] = {
        'status': 'connected' if x_posts else 'partial',
        'label': 'X.com (@umfuturoproximo)',
        'detail': (
            f"{len(x_posts)} post(s) rastreados no painel. "
            + ("Publicação automática ativa." if x_auto_pub else "Modo documento manual (data/social/POSTS_X_MANUAL.md) — cole o link do X ao editar a matéria para marcar como postado.")
        ),
    }

    social_posts = ig_posts + tt_posts + yt_posts + x_posts
    for sp in social_posts:
        if not sp.get('source_origin'):
            sp['source_origin'] = _resolve_source_origin(sp.get('slug'), social_history)

    local_sp = [p for p in social_posts if p.get('source_origin') == 'portal_local']
    ext_sp = [p for p in social_posts if p.get('source_origin') == 'externo_muse']
    origin_comparison = {
        'portal_local': {
            'posts': len(local_sp),
            'views': sum(p.get('views_count', 0) for p in local_sp),
            'avg_views': round(sum(p.get('views_count', 0) for p in local_sp) / len(local_sp), 1) if local_sp else 0,
            'likes': sum(p.get('likes_count', 0) for p in local_sp),
        },
        'externo_muse': {
            'posts': len(ext_sp),
            'views': sum(p.get('views_count', 0) for p in ext_sp),
            'avg_views': round(sum(p.get('views_count', 0) for p in ext_sp) / len(ext_sp), 1) if ext_sp else 0,
            'likes': sum(p.get('likes_count', 0) for p in ext_sp),
        },
    }
    ig_slugs = {p['slug'] for p in ig_posts if p.get('slug')}
    tt_slugs = {p['slug'] for p in tt_posts if p.get('slug')}
    yt_slugs = {p['slug'] for p in yt_posts if p.get('slug')}

    # 3. Consolida artigos do portal
    portal_metrics: List[Dict[str, Any]] = []
    views_to_patch: Dict[str, int] = {}

    for art in articles:
        slug = art.get('slug') or ''
        wc = _strip_html_words(art.get('content') or '')
        embedded_social, yt_url = _extract_social_links(art.get('content') or '')
        hist = social_history.get(slug) or {}

        ga4_item = ga4_by_slug.get(slug) or {}
        gsc_item = gsc_by_slug.get(slug) or {}

        db_views = int(art.get('views_count') or 0)
        real_views = max(db_views, int(ga4_item.get('views') or 0))
        if real_views > db_views:
            views_to_patch[slug] = real_views

        has_ig = bool(slug in ig_slugs or embedded_social.get('instagram') or hist.get('instagram_url'))
        has_tt = bool(slug in tt_slugs or embedded_social.get('tiktok') or hist.get('tiktok_status'))
        has_yt = bool(slug in yt_slugs or yt_url or embedded_social.get('youtube') or hist.get('youtube_url'))
        has_x = bool(embedded_social.get('x') or hist.get('x_status') == 'published' or hist.get('x_url'))

        portal_metrics.append({
            'id': art.get('id'),
            'slug': slug,
            'title': art.get('title') or '',
            'category_name': art.get('category_name') or 'Inteligência Artificial',
            'category_slug': art.get('category_slug') or 'inteligencia-artificial',
            'status': art.get('status') or 'draft',
            'is_original': not bool(art.get('source_url')),
            'word_count': wc,
            'published_at': art.get('published_at') or art.get('created_at'),
            'views_count': real_views,
            'avg_engagement_sec': ga4_item.get('avg_engagement_sec', 0),
            'gsc_clicks': gsc_item.get('clicks', 0),
            'gsc_impressions': gsc_item.get('impressions', 0),
            'gsc_ctr': gsc_item.get('ctr', 0.0),
            'gsc_position': gsc_item.get('position', 0.0),
            'has_instagram': has_ig,
            'has_tiktok': has_tt,
            'has_youtube': has_yt,
            'has_x': has_x,
        })

    if views_to_patch:
        store.update_article_views_in_supabase(views_to_patch)

    published_articles = [a for a in portal_metrics if a['status'] == 'published']
    avg_words = round(sum(a['word_count'] for a in published_articles) / len(published_articles)) if published_articles else 0

    summary = {
        'portal_total_articles': len(portal_metrics),
        'portal_published_articles': len(published_articles),
        'portal_draft_articles': len(portal_metrics) - len(published_articles),
        'portal_original_articles': sum(1 for a in portal_metrics if a['is_original']),
        'portal_adsense_ready_800w': sum(1 for a in portal_metrics if a['is_original'] and a['word_count'] >= 800),
        'portal_avg_word_count': avg_words,
        'portal_total_views': sum(a['views_count'] for a in portal_metrics),
        'social_crossposted_articles': sum(1 for a in portal_metrics if a['has_instagram'] or a['has_tiktok'] or a['has_youtube'] or a['has_x']),
        'social_unposted_published': sum(1 for a in published_articles if not (a['has_instagram'] or a['has_tiktok'])),
        'x_tracked_posts': len(x_posts),
        'origin_comparison': origin_comparison,
        **ga4_summary,
        **gsc_summary,
        **ig_summary,
        **tt_summary,
        **yt_summary,
    }

    heatmap = _compute_timing_heatmap(portal_metrics, social_posts)

    return {
        'integration_health': integration_health,
        'own_metrics': {
            'summary': summary,
            'portal_articles': portal_metrics,
            'social_posts': social_posts,
            'search_console_queries': gsc_queries,
            'timing_heatmap': heatmap,
            'last_collected_at': utc_now_iso(),
        },
    }
