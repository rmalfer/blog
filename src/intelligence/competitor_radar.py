"""
Radar Local de Concorrentes, Benchmark & Content Gaps (100% Zero-Token).

Combina:
- `feedparser` + extrator nativo de Sitemaps XML + `trafilatura` (portais de IA e Robótica).
- `yt-dlp` em modo metadata-only (canais YouTube, Shorts e perfis públicos de vídeo sem chave de API).
- `yake` (extração estatística de palavras-chave sem LLM) + agrupamento de entidades multi-fonte.
- `trendspy` (tendências em alta no Google Trends Brasil/Global).
- Cruzamento automático com o acervo do Supabase para detectar Content Gaps (pautas quentes ainda não publicadas).
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import logging
import re
import statistics
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET
import requests

from .store import utc_now_iso

logger = logging.getLogger(__name__)

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'
)

STOPWORDS_MULTI = {
    'para', 'como', 'mais', 'sobre', 'este', 'esta', 'isso', 'pelo', 'pela', 'com', 'sem', 'uma', 'uns',
    'dos', 'das', 'nos', 'nas', 'seu', 'sua', 'seus', 'suas', 'que', 'por', 'são', 'foi', 'ser', 'tem',
    'with', 'from', 'that', 'this', 'have', 'will', 'your', 'what', 'when', 'where', 'which', 'their',
    'into', 'about', 'after', 'before', 'over', 'under', 'more', 'than', 'new', 'how', 'why', 'could',
    'says', 'heres', 'here', 'just', 'first', 'most', 'make', 'made', 'using', 'used', 'novo', 'nova',
    'novos', 'novas', 'pode', 'podem', 'entre', 'após', 'contra', 'durante', 'ainda', 'muito', 'todos',
    # Ruído editorial / cliques / YouTube genérico
    'introducing', 'insane', 'insanely', 'amazing', 'incredible', 'unbelievable', 'shocking', 'crazy',
    'watch', 'video', 'videos', 'official', 'trailer', 'episode', 'stories', 'story', 'update', 'updated',
    'continuously', 'subscribe', 'channel', 'shorts', 'short', 'today', 'yesterday', 'tomorrow', 'world',
    'fastest', 'biggest', 'best', 'worst', 'next', 'level', 'future', 'real', 'really', 'finally',
    'fully', 'open-sourced', 'opensource', 'fast', 'faster', 'game', 'games', 'legend', 'guardian',
    'presenting', 'announcing', 'released', 'release', 'launching', 'launch', 'powered', 'built',
    'meet', 'check', 'look', 'inside', 'behind', 'scenes', 'demo', 'live', 'stream', 'podcast',
    'interview', 'review', 'hands-on', 'exclusive', 'breaking', 'report', 'news', 'daily', 'weekly',
    'sources', 'source', 'kung', 'love', 'like', 'cool', 'epic', 'wild', 'crazy', 'awesome', 'huge',
}

NOISY_GAP_PATTERNS = [
    r'^(?:robotics?|ai|tech|science)\s+(?:stories?|news|updates?|videos?|shorts?|weekly|daily)$',
    r'^(?:introducing|meet|watch|check\s+out|how\s+to|why\s+we)\b',
    r'\b(?:introducing|insanely\s+fast|continuously\s+updated|fully\s+open[\-\s]?sourced|made\s+game|official\s+video|watch\s+now)\b',
    r'^(?:unitree|figure|tesla|boston\s+dynamics|openai|google|meta|nvidia)\s+(?:introducing|demo|video|update|shorts?|official)$',
    r'^(?:control\s+system|intelligent\s+swarm|game\s+physics|legend\s+guardian)$',
]


def _is_noisy_gap_topic(label: str) -> bool:
    """Retorna True se o tópico for frase genérica de YouTube/menu/clickbait sem substância jornalística."""
    clean = re.sub(r'\s+', ' ', (label or '').strip())
    if len(clean) < 4:
        return True
    low = clean.lower()
    if low in STOPWORDS_MULTI:
        return True
    for pat in NOISY_GAP_PATTERNS:
        if re.search(pat, low, flags=re.I):
            return True
    words = [w for w in re.findall(r'[a-záàâãéêíóôõúç0-9\-]+', low) if w]
    if not words:
        return True
    # Rejeita frases compostas apenas por stopwords/ruído
    meaningful = [w for w in words if w not in STOPWORDS_MULTI and len(w) >= 2]
    if not meaningful:
        return True
    # Rejeita palavra única muito curta ou puramente numérica
    if len(words) == 1 and (len(words[0]) < 4 or words[0].isdigit()):
        return True
    return False

TECH_ENTITY_PATTERNS = [
    r'\b(?:OpenAI|Anthropic|Claude|ChatGPT|GPT-\d+(?:\.\d+)?|Gemini|DeepMind|Google|NVIDIA|Meta|Llama|Mistral|xAI|Grok|DeepSeek|Qwen|Microsoft|Apple)\b',
    r'\b(?:Optimus|Figure\s?\d*|Boston Dynamics|Atlas|Unitree|Digit|Agility|Sanctuary|Apptronik|1X|NEO|Tesla|Humanoid[e]?s?|LiDAR|MCP|Agent[e]?s?)\b',
]


def _extract_keywords_zero_token(text: str, max_kw: int = 6) -> List[str]:
    """Extrai palavras-chave relevantes com YAKE (zero tokens) + entidades técnicas."""
    clean = re.sub(r'<[^>]+>', ' ', text or '')
    clean = re.sub(r'\s+', ' ', clean).strip()
    if not clean:
        return []

    found: List[str] = []
    for pat in TECH_ENTITY_PATTERNS:
        for m in re.findall(pat, clean, flags=re.I):
            val = m.strip()
            if val and val.lower() not in {x.lower() for x in found}:
                found.append(val)

    try:
        import yake

        lang = 'pt' if any(w in clean.lower() for w in (' para ', ' com ', ' robô', ' inteligência ', ' não ')) else 'en'
        kw_extractor = yake.KeywordExtractor(lan=lang, n=2, dedupLim=0.7, top=max_kw)
        for kw, _score in kw_extractor.extract_keywords(clean):
            kw_clean = kw.strip()
            if not _is_noisy_gap_topic(kw_clean):
                if kw_clean.lower() not in {x.lower() for x in found}:
                    found.append(kw_clean)
            if len(found) >= max_kw:
                break
    except Exception:
        words = re.findall(r'\b[A-Za-zÀ-ÿ0-9\-]{4,}\b', clean)
        counts = Counter(w for w in words if not _is_noisy_gap_topic(w))
        for w, _ in counts.most_common(max_kw):
            if w.lower() not in {x.lower() for x in found}:
                found.append(w)
            if len(found) >= max_kw:
                break

    return found[:max_kw]


def _parse_any_date(raw: Any) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip()
    if len(s) == 8 and s.isdigit():
        try:
            return datetime.strptime(s, '%Y%m%d').replace(tzinfo=timezone.utc).isoformat()
        except Exception:
            pass
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00')).isoformat()
    except Exception:
        pass
    try:
        return parsedate_to_datetime(s).astimezone(timezone.utc).isoformat()
    except Exception:
        return None


def _fetch_rss_items(comp: Dict[str, Any], max_items: int = 10) -> List[Dict[str, Any]]:
    import feedparser

    feed_url = (comp.get('feed_url') or '').strip()
    if not feed_url:
        base = comp.get('handle_or_url', '').rstrip('/')
        feed_url = f"{base}/feed/"

    resp = requests.get(feed_url, headers={'User-Agent': USER_AGENT}, timeout=12)
    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)

    items: List[Dict[str, Any]] = []
    for entry in (parsed.entries or [])[:max_items]:
        title = (entry.get('title') or '').strip()
        link = (entry.get('link') or '').strip()
        if not title or not link:
            continue
        summary_raw = entry.get('summary') or entry.get('description') or ''
        summary_clean = re.sub(r'<[^>]+>', ' ', summary_raw)
        summary_clean = re.sub(r'\s+', ' ', summary_clean).strip()[:320]

        pub_iso = (
            _parse_any_date(entry.get('published'))
            or _parse_any_date(entry.get('updated'))
            or utc_now_iso()
        )

        thumb = None
        media_thumbs = entry.get('media_thumbnail') or entry.get('media_content') or []
        if isinstance(media_thumbs, list) and media_thumbs and isinstance(media_thumbs[0], dict):
            thumb = media_thumbs[0].get('url')

        kws = _extract_keywords_zero_token(f"{title}. {summary_clean}")
        items.append({
            'competitor_id': comp['id'],
            'competitor_name': comp['name'],
            'competitor_url': comp.get('handle_or_url', ''),
            'platform': 'portal',
            'url': link,
            'title': title,
            'content_type': 'article',
            'category_slug': comp.get('category_slug', 'inteligencia-artificial'),
            'published_at': pub_iso,
            'duration_seconds': None,
            'views_count': 0,
            'likes_count': 0,
            'comments_count': 0,
            'shares_count': 0,
            'engagement_rate': 0.0,
            'benchmark_percentile': 50.0,
            'keywords': kws,
            'thumbnail_url': thumb,
            'excerpt': summary_clean,
        })
    return items


def _fetch_sitemap_items(comp: Dict[str, Any], max_items: int = 10) -> List[Dict[str, Any]]:
    """Fallback zero-token para portais sem RSS usando XML Sitemap + Trafilatura."""
    sitemap_url = (comp.get('sitemap_url') or '').strip()
    if not sitemap_url:
        base = comp.get('handle_or_url', '').rstrip('/')
        sitemap_url = f"{base}/sitemap.xml"

    r = requests.get(sitemap_url, headers={'User-Agent': USER_AGENT}, timeout=12)
    r.raise_for_status()
    raw_bytes = gzip.decompress(r.content) if sitemap_url.endswith('.gz') else r.content
    root = ET.fromstring(raw_bytes)

    ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    sub_sitemaps = [el.text.strip() for el in root.findall('.//sm:sitemap/sm:loc', ns) if el.text]
    if sub_sitemaps:
        r2 = requests.get(sub_sitemaps[0], headers={'User-Agent': USER_AGENT}, timeout=12)
        if r2.ok:
            b2 = gzip.decompress(r2.content) if sub_sitemaps[0].endswith('.gz') else r2.content
            root = ET.fromstring(b2)

    urls: List[Tuple[str, Optional[str]]] = []
    for url_el in root.findall('.//sm:url', ns):
        loc_el = url_el.find('sm:loc', ns)
        mod_el = url_el.find('sm:lastmod', ns)
        if loc_el is not None and loc_el.text:
            urls.append((loc_el.text.strip(), mod_el.text.strip() if (mod_el is not None and mod_el.text) else None))
        if len(urls) >= max_items:
            break

    items: List[Dict[str, Any]] = []
    for link, lastmod in urls[:max_items]:
        title = link.rstrip('/').split('/')[-1].replace('-', ' ').title()
        excerpt = ''
        try:
            import trafilatura

            downloaded = trafilatura.fetch_url(link)
            if downloaded:
                meta = trafilatura.extract_metadata(downloaded)
                if meta and meta.title:
                    title = meta.title
                txt = trafilatura.extract(downloaded, include_comments=False) or ''
                excerpt = txt[:280].strip()
        except Exception:
            pass

        items.append({
            'competitor_id': comp['id'],
            'competitor_name': comp['name'],
            'competitor_url': comp.get('handle_or_url', ''),
            'platform': 'portal',
            'url': link,
            'title': title,
            'content_type': 'article',
            'category_slug': comp.get('category_slug', 'inteligencia-artificial'),
            'published_at': _parse_any_date(lastmod) or utc_now_iso(),
            'duration_seconds': None,
            'views_count': 0,
            'likes_count': 0,
            'comments_count': 0,
            'shares_count': 0,
            'engagement_rate': 0.0,
            'benchmark_percentile': 50.0,
            'keywords': _extract_keywords_zero_token(f"{title}. {excerpt}"),
            'thumbnail_url': None,
            'excerpt': excerpt,
        })
    return items


def _fetch_video_competitor_items(comp: Dict[str, Any], max_items: int = 6) -> List[Dict[str, Any]]:
    """Extrai métricas públicas reais (views, likes, comments, duração, tags) via yt-dlp sem chave de API."""
    import yt_dlp

    target_url = comp.get('handle_or_url', '').strip()
    if not target_url:
        return []

    flat_opts = {
        'extract_flat': True,
        'playlistend': max_items,
        'skip_download': True,
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': True,
    }

    entries = []
    with yt_dlp.YoutubeDL(flat_opts) as ydl:
        info = ydl.extract_info(target_url, download=False)
        if info:
            entries = (info.get('entries') or [info])[:max_items]

    items: List[Dict[str, Any]] = []
    detail_opts = {
        'skip_download': True,
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': True,
    }

    for entry in entries:
        if not entry:
            continue
        vid_url = entry.get('url') or entry.get('webpage_url') or ''
        if vid_url and not vid_url.startswith('http'):
            if comp.get('platform') == 'youtube':
                vid_url = f"https://www.youtube.com/watch?v={vid_url}"

        title = entry.get('title') or ''
        views = int(entry.get('view_count') or 0)
        likes = int(entry.get('like_count') or 0)
        comments = int(entry.get('comment_count') or 0)
        duration = entry.get('duration')
        upload_date = entry.get('upload_date') or entry.get('timestamp')
        thumb = entry.get('thumbnail')
        desc = entry.get('description') or ''

        # Busca detalhes completos (likes/comments/upload_date) nos primeiros itens se vieram só do flat playlist
        if vid_url and (likes == 0 and upload_date is None) and len(items) < 4:
            try:
                with yt_dlp.YoutubeDL(detail_opts) as dydl:
                    d = dydl.extract_info(vid_url, download=False)
                    if d:
                        title = d.get('title') or title
                        views = int(d.get('view_count') or views)
                        likes = int(d.get('like_count') or likes)
                        comments = int(d.get('comment_count') or comments)
                        duration = d.get('duration') or duration
                        upload_date = d.get('upload_date') or d.get('release_date')
                        thumb = d.get('thumbnail') or thumb
                        desc = (d.get('description') or '')[:280]
            except Exception:
                pass

        if not title or not vid_url:
            continue

        plat = comp.get('platform', 'youtube')
        is_short = bool((duration and duration <= 65) or '/shorts/' in vid_url)
        ctype = 'tiktok' if plat == 'tiktok' else ('reel' if plat == 'instagram' else ('short' if is_short else 'video'))
        er = round(((likes + comments) / views) * 100, 3) if views > 0 else 0.0
        pub_iso = (
            datetime.fromtimestamp(int(upload_date), tz=timezone.utc).isoformat()
            if isinstance(upload_date, (int, float))
            else (_parse_any_date(upload_date) or utc_now_iso())
        )

        items.append({
            'competitor_id': comp['id'],
            'competitor_name': comp['name'],
            'competitor_url': target_url,
            'platform': plat,
            'url': vid_url,
            'title': title,
            'content_type': ctype,
            'category_slug': comp.get('category_slug', 'inteligencia-artificial'),
            'published_at': pub_iso,
            'duration_seconds': int(duration) if duration else None,
            'views_count': views,
            'likes_count': likes,
            'comments_count': comments,
            'shares_count': 0,
            'engagement_rate': er,
            'benchmark_percentile': 50.0,
            'keywords': _extract_keywords_zero_token(f"{title}. {desc}"),
            'thumbnail_url': thumb,
            'excerpt': desc[:260] if desc else None,
        })

    return items


def _normalize_percentiles(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calcula percentil relativo (0-100) dentro da categoria/plataforma e sumariza benchmark."""
    by_group: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        by_group[(it['category_slug'], it['platform'])].append(it)

    for (_cat, plat), group in by_group.items():
        if plat == 'portal':
            # Para artigos públicos (sem views públicas), ranqueia por riqueza de entidades + frescor
            for idx, it in enumerate(group):
                it['benchmark_percentile'] = round(max(30.0, 96.0 - (idx * 3.5)), 1)
        else:
            sorted_g = sorted(group, key=lambda x: (x.get('views_count', 0), x.get('engagement_rate', 0)))
            n = max(1, len(sorted_g))
            for rank_idx, it in enumerate(sorted_g):
                it['benchmark_percentile'] = round(((rank_idx + 1) / n) * 100.0, 1)

    video_items = [x for x in items if x.get('views_count', 0) > 0]
    median_views = int(statistics.median([x['views_count'] for x in video_items])) if video_items else 0
    median_er = round(statistics.median([x['engagement_rate'] for x in video_items if x['engagement_rate'] > 0]), 2) if any(x['engagement_rate'] > 0 for x in video_items) else 0.0

    dur_buckets = {'curto_ate_35s': [], 'medio_36_90s': [], 'longo_90s_mais': []}
    for v in video_items:
        d = v.get('duration_seconds') or 0
        if 0 < d <= 35:
            dur_buckets['curto_ate_35s'].append(v['views_count'])
        elif 35 < d <= 90:
            dur_buckets['medio_36_90s'].append(v['views_count'])
        elif d > 90:
            dur_buckets['longo_90s_mais'].append(v['views_count'])

    hook_styles = Counter()
    for it in items:
        t = (it.get('title') or '').strip()
        if '?' in t or t.lower().startswith(('como ', 'por que ', 'why ', 'how ', 'what ')):
            hook_styles['Pergunta / Como funciona'] += 1
        elif re.search(r'\b\d+(?:[\.,]\d+)?(?:\s?%|\s?x|B\b|M\b|bilh|milh)', t, re.I):
            hook_styles['Dado Numérico / Escala'] += 1
        else:
            hook_styles['Notícia Direta / Lançamento'] += 1

    return {
        'total_competitor_items': len(items),
        'video_median_views': median_views,
        'video_median_engagement_rate': median_er,
        'avg_views_by_duration': {
            k: int(sum(vals) / len(vals)) if vals else 0 for k, vals in dur_buckets.items()
        },
        'dominant_hook_styles': dict(hook_styles),
        'last_benchmarked_at': utc_now_iso(),
    }


def _fetch_google_trends_tech() -> List[Dict[str, Any]]:
    """Consulta tendências reais de tecnologia/ciência no Brasil via trendspy (zero tokens)."""
    trends_found: List[Dict[str, Any]] = []
    try:
        from trendspy import Trends

        tr = Trends()
        trending = tr.trending_now(geo='BR')
        tech_terms = (
            'ia', 'ai', 'gpt', 'google', 'apple', 'nvidia', 'tesla', 'robô', 'robot', 'meta',
            'whatsapp', 'chip', 'openai', 'claude', 'gemini', 'deepseek', 'elon', 'microsoft',
            'samsung', 'ciência', 'nasa', 'spacex', 'starship', 'starlink', 'foguete', 'satélite',
            'marte', 'lua', 'dados', 'cyber', 'android', 'iphone', 'startup',
            'vacina', 'biotec', 'genoma', 'dna', 'câncer', 'alzheimer', 'saúde', 'medicina',
        )
        for item in trending[:40]:
            kw = getattr(item, 'keyword', None) or (item.get('keyword') if isinstance(item, dict) else str(item))
            if not kw:
                continue
            kw_str = str(kw).strip()
            vol = getattr(item, 'volume', 0) or 0
            if any(t in kw_str.lower() for t in tech_terms):
                low_kw = kw_str.lower()
                if any(r in low_kw for r in ('robô', 'robot', 'tesla', 'optimus')):
                    cat = 'robos-humanoides'
                elif any(s in low_kw for s in ('nasa', 'spacex', 'starship', 'starlink', 'foguete', 'satélite', 'marte', 'lua', 'espacial')):
                    cat = 'exploracao-espacial'
                elif any(h in low_kw for h in ('vacina', 'biotec', 'genoma', 'dna', 'câncer', 'alzheimer', 'saúde', 'medicina')):
                    cat = 'saude-biotec'
                else:
                    cat = 'inteligencia-artificial'
                trends_found.append({
                    'topic': kw_str,
                    'category_slug': cat,
                    'volume': int(vol) if isinstance(vol, (int, float)) else 0,
                })
    except Exception as e:
        logger.debug("Google Trends live lookup aviso: %s", e)
    return trends_found[:10]


def detect_trends_and_content_gaps(
    competitor_items: List[Dict[str, Any]],
    own_articles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Cruza tópicos quentes dos concorrentes + Google Trends contra as matérias do nosso portal."""
    own_corpus = [
        {
            'slug': a.get('slug', ''),
            'title_lower': (a.get('title') or '').lower(),
        }
        for a in own_articles
    ]

    def _match_own_article(topic_str: str) -> Optional[str]:
        toks = [w for w in re.findall(r'[a-záàâãéêíóôõúç0-9\.]{3,}', topic_str.lower()) if w not in STOPWORDS_MULTI]
        if not toks:
            return None
        for art in own_corpus:
            if topic_str.lower() in art['title_lower']:
                return art['slug']
            if len(toks) >= 2 and all(t in art['title_lower'] for t in toks[:2]):
                return art['slug']
        return None

    # 1. Agrupa entidades e palavras-chave citadas por múltiplos itens/concorrentes
    topic_buckets: Dict[str, Dict[str, Any]] = {}
    for it in competitor_items:
        for kw in (it.get('keywords') or [])[:4]:
            norm = kw.strip()
            if _is_noisy_gap_topic(norm):
                continue
            key = norm.lower()
            b = topic_buckets.setdefault(
                key,
                {
                    'label': norm,
                    'category_slug': it.get('category_slug', 'inteligencia-artificial'),
                    'competitors': set(),
                    'items': [],
                    'max_views': 0,
                },
            )
            b['competitors'].add(it.get('competitor_name', ''))
            b['items'].append(it)
            b['max_views'] = max(b['max_views'], int(it.get('views_count') or 0))

    opportunities: List[Dict[str, Any]] = []
    for key, b in topic_buckets.items():
        comp_count = len(b['competitors'])
        item_count = len(b['items'])
        if comp_count < 2 and item_count < 2 and b['max_views'] < 10000:
            continue

        matched_slug = _match_own_article(b['label'])
        already = bool(matched_slug)
        heat = min(
            99.0,
            round(42.0 + (comp_count * 16.0) + (item_count * 5.0) + (12.0 if b['max_views'] > 25000 else 0.0), 1),
        )
        sample_titles = [x['title'] for x in b['items'][:3]]
        opportunities.append({
            'id': 'trend-' + hashlib.md5(key.encode('utf-8')).hexdigest()[:10],
            'topic': b['label'],
            'category_slug': b['category_slug'],
            'source_type': 'competitor_cluster' if already else 'content_gap',
            'heat_score': heat,
            'competitor_mentions': item_count,
            'already_covered': already,
            'matching_article_slug': matched_slug,
            'suggested_angle': (
                f"Content Gap detectado ({comp_count} fontes): produzir análise técnica em português explicando o impacto prático de {b['label']} + Reel curto de 24s."
                if not already
                else f"Tema quente já coberto em /{matched_slug}: aproveite a tração para gerar Reel com nova abertura ou Carrossel 4:5."
            ),
            'suggested_formats': ['article', 'reel', 'carousel'] if not already else ['reel', 'carousel'],
            'evidence': [
                {
                    'source': x.get('competitor_name', ''),
                    'title': x.get('title', ''),
                    'url': x.get('url', ''),
                    'views': x.get('views_count', 0),
                }
                for x in b['items'][:4]
            ],
            'detected_at': utc_now_iso(),
        })

    # 2. Adiciona tendências em tempo real do Google Trends Brasil
    for gt in _fetch_google_trends_tech():
        matched_slug = _match_own_article(gt['topic'])
        opportunities.append({
            'id': 'gt-' + hashlib.md5(gt['topic'].lower().encode('utf-8')).hexdigest()[:10],
            'topic': gt['topic'],
            'category_slug': gt['category_slug'],
            'source_type': 'google_trends',
            'heat_score': 88.0,
            'competitor_mentions': 1,
            'already_covered': bool(matched_slug),
            'matching_article_slug': matched_slug,
            'suggested_angle': f"Busca em alta no Google Brasil agora ('{gt['topic']}'): excelente janela para Google Discover e Short/Reel explicativo.",
            'suggested_formats': ['article', 'reel'],
            'evidence': [{'source': 'Google Trends BR', 'title': f"Volume em ascensão: {gt['topic']}", 'views': gt.get('volume', 0)}],
            'detected_at': utc_now_iso(),
        })

    opportunities.sort(key=lambda x: (not x['already_covered'], x['heat_score'], x['competitor_mentions']), reverse=True)
    return opportunities[:45]


def run_competitor_radar(
    competitors: List[Dict[str, Any]],
    own_articles: List[Dict[str, Any]],
    max_per_competitor: int = 6,
) -> Dict[str, Any]:
    """Executa varredura de todos os concorrentes ativos + benchmark + detecção de Content Gaps."""
    all_items: List[Dict[str, Any]] = []
    updated_competitors: List[Dict[str, Any]] = []

    for comp in competitors:
        c_copy = dict(comp)
        if not c_copy.get('is_active', True):
            updated_competitors.append(c_copy)
            continue

        plat = c_copy.get('platform', 'portal')
        logger.info("📡 Analisando concorrente [%s] %s...", plat.upper(), c_copy.get('name'))
        fetched: List[Dict[str, Any]] = []
        try:
            if plat == 'portal':
                try:
                    fetched = _fetch_rss_items(c_copy, max_items=max_per_competitor)
                except Exception as rss_err:
                    logger.debug("RSS falhou para %s (%s), tentando Sitemap XML...", c_copy.get('name'), rss_err)
                    fetched = _fetch_sitemap_items(c_copy, max_items=max_per_competitor)
            else:
                fetched = _fetch_video_competitor_items(c_copy, max_items=max_per_competitor)
            c_copy['last_checked_at'] = utc_now_iso()
        except Exception as e:
            logger.warning("Aviso ao coletar concorrente %s: %s", c_copy.get('name'), e)

        all_items.extend(fetched)
        updated_competitors.append(c_copy)

    benchmark_summary = _normalize_percentiles(all_items)
    all_items.sort(key=lambda x: (x.get('benchmark_percentile', 0), x.get('views_count', 0)), reverse=True)
    trends = detect_trends_and_content_gaps(all_items, own_articles)

    return {
        'competitors': updated_competitors,
        'competitor_items': all_items,
        'benchmark_summary': benchmark_summary,
        'trends': trends,
    }
