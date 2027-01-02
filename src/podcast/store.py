"""
Persistência Híbrida e Motor de Pré-Seleção Editorial para o Podcast & Audiobooks.

- Sincroniza o catálogo de episódios com `data/podcast/state.json` e `public.sync_logs`
  (`source='podcast_hub_state'`), alimentando instantaneamente `/podcast/feed.xml` na Vercel.
- Vincula o MP3 narrado de cada matéria diretamente ao registro em `public.articles`
  (`<!-- ufp-audio:{...} -->`), preservando categorias extras, vídeos do YouTube e posts sociais.
- Pré-seleciona automaticamente quais matérias publicadas entram:
  1. No próximo **Radar Um Futuro Próximo** (giro de 3–4 notícias a cada 3 dias, diversificando categorias);
  2. Como **Dossiê Técnico / Deep Dive** (guias densos e perenes >= 950 palavras);
  3. Na fila de **Narração de Artigos ("Ouvir esta Matéria")**.
"""

from datetime import datetime, timezone
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PODCAST_DIR = BASE_DIR / 'data' / 'podcast'
STATE_FILE = PODCAST_DIR / 'state.json'
ENV_LOCAL_FILE = BASE_DIR / '.env.local'
PODCAST_SYNC_SOURCE = 'podcast_hub_state'

DEFAULT_R2_PUBLIC_URL = 'https://pub-4219b2ba35ca4d578673955bfefb4d70.r2.dev'
DEFAULT_SITE_URL = 'https://umfuturoproximo.com.br'

UFP_AUDIO_RE = re.compile(r'<!--\s*ufp-audio:(\{[\s\S]*?\})\s*-->\s*', re.IGNORECASE)

DEEP_DIVE_HINTS = (
    'guia',
    'arquitetura',
    'como rodar',
    'como criar',
    'como avaliar',
    'na prática',
    'protocol',
    'mcp',
    'rag',
    'quantização',
    'sensores',
    'atuadores',
    'vla',
    'soberania',
    'unit economics',
    'evals',
)


def _read_env_local() -> Dict[str, str]:
    env_map: Dict[str, str] = {}
    if ENV_LOCAL_FILE.exists():
        for raw in ENV_LOCAL_FILE.read_text(encoding='utf-8', errors='ignore').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            env_map[k.strip()] = v.strip().strip('"').strip("'")
    return env_map


def default_shows_config(
    r2_base_url: str = DEFAULT_R2_PUBLIC_URL,
    site_url: str = DEFAULT_SITE_URL,
) -> Dict[str, Any]:
    year = datetime.now(timezone.utc).year
    r2 = r2_base_url.rstrip('/')
    site = site_url.rstrip('/')
    return {
        'principal': {
            'slug': 'principal',
            'title': 'Um Futuro Próximo',
            'subtitle': 'O que hoje parece ficção, amanhã é manchete — IA, Robótica Humanoide e Deep Tech',
            'description': (
                'O que hoje parece ficção, amanhã é manchete. Análises técnicas, giros de notícias '
                'e dossiês aprofundados sobre Inteligência Artificial, Robôs Humanoides, Biotecnologia, '
                'Exploração Espacial e Tecnologias Emergentes, com apresentação e curadoria editorial de Riccardo Malfer. '
                f'Leia as reportagens completas em {site}'
            ),
            'author': 'Riccardo Malfer',
            'owner_name': 'Riccardo Malfer',
            'owner_email': 'rmalfer@gmail.com',
            'language': 'pt-BR',
            'copyright': f'© {year} Um Futuro Próximo — Riccardo Malfer',
            'cover_url': f'{r2}/podcast/covers/show-cover-3000.jpg',
            'website_url': f'{site}/podcast',
            'feed_url': f'{site}/podcast/feed.xml',
            'itunes_type': 'episodic',
            'explicit': False,
            'categories': [
                {'category': 'Technology'},
                {'category': 'News', 'subcategory': 'Tech News'},
                {'category': 'Science'},
            ],
            'apple_podcasts_url': 'https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857',
            'spotify_url': 'https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI',
        },
        'dossies': {
            'slug': 'dossies',
            'title': 'Um Futuro Próximo: Dossiês & Engenharia',
            'subtitle': 'Guias técnicos de arquitetura de IA, LLMs locais e robótica humanoide',
            'description': (
                'Episódios especiais de mergulho técnico em arquitetura de Inteligência Artificial em produção, '
                'LLMs locais, protocolos de agentes, sensores e engenharia de robôs humanoides. '
                f'Apresentado por Riccardo Malfer em {site}'
            ),
            'author': 'Riccardo Malfer',
            'owner_name': 'Riccardo Malfer',
            'owner_email': 'rmalfer@gmail.com',
            'language': 'pt-BR',
            'copyright': f'© {year} Um Futuro Próximo — Riccardo Malfer',
            'cover_url': f'{r2}/podcast/covers/show-deepdive-3000.jpg',
            'website_url': f'{site}/podcast',
            'feed_url': f'{site}/podcast/dossies/feed.xml',
            'itunes_type': 'episodic',
            'explicit': False,
            'categories': [
                {'category': 'Technology'},
                {'category': 'Science'},
            ],
            'apple_podcasts_url': 'https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857',
            'spotify_url': 'https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI',
        },
    }


def extract_article_audio_meta(raw_content: str) -> Optional[Dict[str, Any]]:
    match = None
    for m in UFP_AUDIO_RE.finditer(raw_content or ''):
        match = m
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        if isinstance(data, dict) and data.get('url'):
            return data
    except Exception:
        pass
    return None


def inject_article_audio_meta(raw_content: str, audio_meta: Dict[str, Any]) -> str:
    """Injeta ou atualiza `<!-- ufp-audio:{...} -->` no topo de `content` sem tocar nas demais tags `ufp-*`."""
    cleaned = UFP_AUDIO_RE.sub('', raw_content or '').lstrip()
    serialized = json.dumps(audio_meta, ensure_ascii=False).replace('-->', '--\\u003e')
    return f"<!-- ufp-audio:{serialized} -->\n{cleaned}"


def strip_html_plain(html: str) -> str:
    txt = re.sub(r'<!--[\s\S]*?-->', ' ', html or '')
    txt = re.sub(r'<[^>]+>', ' ', txt)
    return re.sub(r'\s+', ' ', txt).strip()


class PodcastStore:
    def __init__(self, settings: Dict[str, Any], r2_public_url: str = DEFAULT_R2_PUBLIC_URL):
        env_local = _read_env_local()
        sb_cfg = settings.get('supabase') or {}
        portal_cfg = settings.get('portal') or {}

        self.site_url = (
            env_local.get('NEXT_PUBLIC_SITE_URL')
            or portal_cfg.get('base_url')
            or DEFAULT_SITE_URL
        ).rstrip('/')
        if 'vercel.app' in self.site_url:
            self.site_url = DEFAULT_SITE_URL

        self.r2_public_url = r2_public_url.rstrip('/')
        self.supabase_url = (
            os.environ.get('NEXT_PUBLIC_SUPABASE_URL')
            or env_local.get('NEXT_PUBLIC_SUPABASE_URL')
            or sb_cfg.get('url')
            or ''
        ).rstrip('/')
        self.supabase_key = (
            os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
            or env_local.get('SUPABASE_SERVICE_ROLE_KEY')
            or sb_cfg.get('service_role_key')
            or env_local.get('NEXT_PUBLIC_SUPABASE_ANON_KEY')
            or sb_cfg.get('publishable_key')
            or ''
        ).strip()

    def _headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        h = {
            'apikey': self.supabase_key,
            'Authorization': f'Bearer {self.supabase_key}',
            'Content-Type': 'application/json',
        }
        if prefer:
            h['Prefer'] = prefer
        return h

    def load_state(self) -> Dict[str, Any]:
        base_state: Dict[str, Any] = {
            'schema_version': '1.0',
            'updated_at': datetime.now(timezone.utc).isoformat(),
            'r2_public_base_url': self.r2_public_url,
            'shows': default_shows_config(self.r2_public_url, self.site_url),
            'episodes': [],
        }

        local_state = None
        if STATE_FILE.exists():
            try:
                local_state = json.loads(STATE_FILE.read_text(encoding='utf-8'))
            except Exception as e:
                logger.warning("Aviso ao ler %s: %s", STATE_FILE, e)

        cloud_state = self._fetch_cloud_state()
        chosen = local_state or cloud_state
        if local_state and cloud_state:
            if (cloud_state.get('updated_at') or '') > (local_state.get('updated_at') or ''):
                chosen = cloud_state

        if chosen:
            base_state['updated_at'] = chosen.get('updated_at') or base_state['updated_at']
            base_state['r2_public_base_url'] = chosen.get('r2_public_base_url') or self.r2_public_url
            for s_key, s_val in (chosen.get('shows') or {}).items():
                if s_key in base_state['shows'] and isinstance(s_val, dict):
                    base_state['shows'][s_key].update(s_val)
            base_state['episodes'] = chosen.get('episodes') or []

        return base_state

    def _fetch_cloud_state(self) -> Optional[Dict[str, Any]]:
        if not self.supabase_url or not self.supabase_key:
            return None
        try:
            res = requests.get(
                f"{self.supabase_url}/rest/v1/sync_logs",
                headers=self._headers(),
                params={
                    'select': 'id,details,started_at',
                    'source': f'eq.{PODCAST_SYNC_SOURCE}',
                    'order': 'started_at.desc',
                    'limit': '1',
                },
                timeout=15,
            )
            if res.ok:
                rows = res.json()
                if rows and isinstance(rows[0].get('details'), dict):
                    return rows[0]['details']
        except Exception as e:
            logger.warning("Aviso ao consultar estado do podcast no Supabase: %s", e)
        return None

    def save_state(self, state: Dict[str, Any], sync_cloud: bool = True) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        state['updated_at'] = now_iso
        state['r2_public_base_url'] = self.r2_public_url
        state['episodes'] = sorted(
            state.get('episodes') or [],
            key=lambda e: e.get('published_at') or '',
            reverse=True,
        )

        PODCAST_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')

        if sync_cloud and self.supabase_url and self.supabase_key:
            self._sync_to_cloud(state, now_iso)

    def _sync_to_cloud(self, state: Dict[str, Any], now_iso: str) -> None:
        payload = {
            'source': PODCAST_SYNC_SOURCE,
            'started_at': now_iso,
            'finished_at': now_iso,
            'status': 'completed',
            'total_read': len(state.get('episodes') or []),
            'total_published': sum(
                1 for e in (state.get('episodes') or []) if e.get('status') == 'published'
            ),
            'errors_count': 0,
            'details': state,
        }
        try:
            chk = requests.get(
                f"{self.supabase_url}/rest/v1/sync_logs",
                headers=self._headers(),
                params={
                    'select': 'id',
                    'source': f'eq.{PODCAST_SYNC_SOURCE}',
                    'order': 'started_at.desc',
                    'limit': '1',
                },
                timeout=15,
            )
            existing_id = chk.json()[0]['id'] if (chk.ok and chk.json()) else None
            if existing_id:
                up = requests.patch(
                    f"{self.supabase_url}/rest/v1/sync_logs",
                    headers=self._headers(),
                    params={'id': f'eq.{existing_id}'},
                    json=payload,
                    timeout=20,
                )
                up.raise_for_status()
            else:
                ins = requests.post(
                    f"{self.supabase_url}/rest/v1/sync_logs",
                    headers=self._headers('return=minimal'),
                    json=payload,
                    timeout=20,
                )
                ins.raise_for_status()
            logger.info("☁️ Catálogo de Podcast sincronizado com Supabase (%d episódios).", payload['total_published'])
        except Exception as e:
            logger.error("Erro ao sincronizar Podcast Hub com Supabase: %s", e)

    def upsert_episode(self, state: Dict[str, Any], episode: Dict[str, Any], sync_cloud: bool = True) -> None:
        eps = [
            e for e in (state.get('episodes') or [])
            if e.get('id') != episode.get('id') and e.get('slug') != episode.get('slug')
        ]
        eps.append(episode)
        state['episodes'] = eps
        self.save_state(state, sync_cloud=sync_cloud)

    def next_episode_number(self, state: Dict[str, Any], show_slug: str = 'principal') -> int:
        nums = [
            int(e.get('episode_number') or 0)
            for e in (state.get('episodes') or [])
            if e.get('episode_type') != 'trailer'
            and (e.get('show_slug', 'principal') == show_slug or show_slug == 'principal')
        ]
        return (max(nums) if nums else 0) + 1

    def fetch_published_articles(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not self.supabase_url or not self.supabase_key:
            return []
        res = requests.get(
            f"{self.supabase_url}/rest/v1/articles",
            headers=self._headers(),
            params={
                'select': 'id,title,slug,excerpt,content,category_name,category_slug,image_url,source_url,author_name,status,is_featured,views_count,published_at,updated_at',
                'status': 'eq.published',
                'order': 'published_at.desc',
                'limit': str(limit),
            },
            timeout=20,
        )
        res.raise_for_status()
        articles = res.json() or []
        for art in articles:
            plain = strip_html_plain(art.get('content') or '')
            art['plain_text'] = plain
            art['word_count'] = len(plain.split())
            art['audio_meta'] = extract_article_audio_meta(art.get('content') or '')
        return articles

    def attach_audio_to_article(
        self,
        article_id: str,
        raw_content: str,
        audio_meta: Dict[str, Any],
    ) -> None:
        new_content = inject_article_audio_meta(raw_content, audio_meta)
        res = requests.patch(
            f"{self.supabase_url}/rest/v1/articles",
            headers=self._headers('return=minimal'),
            params={'id': f'eq.{article_id}'},
            json={
                'content': new_content,
                'updated_at': datetime.now(timezone.utc).isoformat(),
            },
            timeout=20,
        )
        res.raise_for_status()
        logger.info("🎧 Player 'Ouvir esta Matéria' ativado no artigo ID=%s (%s)", article_id, audio_meta.get('url'))


def preselect_articles_for_podcast(
    articles: List[Dict[str, Any]],
    state: Dict[str, Any],
    radar_size: int = 3,
) -> Dict[str, Any]:
    """
    Classifica e pré-seleciona matérias publicadas ainda não cobertas no podcast:
    - `next_radar_batch`: 3 a 4 matérias recentes diversificando editorias (IA, Robôs, Saúde & Biotec, Exploração Espacial, Startups)
      para o giro de notícias a cada 3 dias.
    - `deep_dive_candidates`: Guias técnicos densos (>= 950 palavras) ideais para episódios individuais.
    - `pending_article_audiobooks`: Artigos publicados que ainda não possuem player de áudio embutido.
    """
    covered_slugs = set()
    for ep in state.get('episodes') or []:
        for s in ep.get('article_slugs') or []:
            covered_slugs.add(s)

    uncovered = [a for a in articles if a.get('slug') not in covered_slugs]

    def score_article(a: Dict[str, Any]) -> Tuple[float, bool]:
        wc = int(a.get('word_count') or 0)
        views = int(a.get('views_count') or 0)
        title_l = (a.get('title') or '').lower()
        is_deep = wc >= 950 and any(h in title_l for h in DEEP_DIVE_HINTS)
        score = min(40.0, wc / 30.0) + min(25.0, views * 2.5) + (15.0 if a.get('is_featured') else 0.0)
        return round(score, 1), is_deep

    scored = []
    for a in uncovered:
        sc, is_deep = score_article(a)
        item = dict(a)
        item['podcast_score'] = sc
        item['is_deep_dive_candidate'] = is_deep
        scored.append(item)

    # Radar de 3 dias: prioriza frescor (ordem de publicação recente) + diversidade de categorias!
    radar_batch: List[Dict[str, Any]] = []
    used_cats = set()
    for a in scored:
        cat = a.get('category_slug') or 'geral'
        if cat not in used_cats and len(radar_batch) < radar_size:
            radar_batch.append(a)
            used_cats.add(cat)
    for a in scored:
        if len(radar_batch) >= radar_size:
            break
        if a['slug'] not in {x['slug'] for x in radar_batch}:
            radar_batch.append(a)

    deep_dives = sorted(
        [a for a in scored if a['is_deep_dive_candidate']],
        key=lambda x: (x['podcast_score'], x.get('word_count', 0)),
        reverse=True,
    )

    pending_audiobooks = [a for a in articles if not a.get('audio_meta')]

    return {
        'covered_count': len(covered_slugs),
        'uncovered_count': len(uncovered),
        'next_radar_batch': radar_batch,
        'deep_dive_candidates': deep_dives[:8],
        'pending_article_audiobooks': pending_audiobooks,
    }
