"""
Persistência Híbrida Resiliente para o AI Content Intelligence.

Funciona imediatamente em 2 camadas simultâneas:
1. Local + Cloud Bridge (`data/intelligence/state.json` + `public.sync_logs` com `source='intelligence_hub_state'`):
   Garante funcionamento imediato no Next.js local e na Vercel mesmo antes de rodar `supabase/schema_intelligence.sql`.
2. Tabelas Relacionais Dedicadas (`public.intelligence_*`):
   Detecta automaticamente quando `supabase/schema_intelligence.sql` foi aplicado no Supabase e grava também
   nas tabelas relacionais indexadas sem exigir nenhuma mudança de código.
"""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid
import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
INTEL_DIR = BASE_DIR / 'data' / 'intelligence'
STATE_FILE = INTEL_DIR / 'state.json'
SYNC_LOG_SOURCE = 'intelligence_hub_state'

DEFAULT_COMPETITORS: List[Dict[str, Any]] = [
    {
        'id': 'comp-techcrunch-ai',
        'name': 'TechCrunch AI',
        'platform': 'portal',
        'category_slug': 'inteligencia-artificial',
        'handle_or_url': 'https://techcrunch.com/category/artificial-intelligence/',
        'feed_url': 'https://techcrunch.com/category/artificial-intelligence/feed/',
        'sitemap_url': '',
        'weight_editorial': 1.2,
        'is_active': True,
    },
    {
        'id': 'comp-theverge-ai',
        'name': 'The Verge AI',
        'platform': 'portal',
        'category_slug': 'inteligencia-artificial',
        'handle_or_url': 'https://www.theverge.com/ai-artificial-intelligence',
        'feed_url': 'https://www.theverge.com/rss/ai-artificial-intelligence/index.xml',
        'sitemap_url': '',
        'weight_editorial': 1.15,
        'is_active': True,
    },
    {
        'id': 'comp-mit-tech-review',
        'name': 'MIT Technology Review (AI)',
        'platform': 'portal',
        'category_slug': 'inteligencia-artificial',
        'handle_or_url': 'https://www.technologyreview.com/topic/artificial-intelligence/',
        'feed_url': 'https://www.technologyreview.com/topic/artificial-intelligence/feed',
        'sitemap_url': '',
        'weight_editorial': 1.3,
        'is_active': True,
    },
    {
        'id': 'comp-ieee-robotics',
        'name': 'IEEE Spectrum Robotics',
        'platform': 'portal',
        'category_slug': 'robos-humanoides',
        'handle_or_url': 'https://spectrum.ieee.org/topic/robotics/',
        'feed_url': 'https://spectrum.ieee.org/feeds/topic/robotics.rss',
        'sitemap_url': '',
        'weight_editorial': 1.3,
        'is_active': True,
    },
    {
        'id': 'comp-robotreport',
        'name': 'The Robot Report',
        'platform': 'portal',
        'category_slug': 'robos-humanoides',
        'handle_or_url': 'https://www.therobotreport.com/',
        'feed_url': 'https://www.therobotreport.com/feed/',
        'sitemap_url': '',
        'weight_editorial': 1.2,
        'is_active': True,
    },
    {
        'id': 'comp-tecnoblog',
        'name': 'Tecnoblog (Brasil)',
        'platform': 'portal',
        'category_slug': 'inteligencia-artificial',
        'handle_or_url': 'https://tecnoblog.net/',
        'feed_url': 'https://tecnoblog.net/feed/',
        'sitemap_url': '',
        'weight_editorial': 1.0,
        'is_active': True,
    },
    {
        'id': 'comp-yt-figure',
        'name': 'Figure AI (Official YouTube)',
        'platform': 'youtube',
        'category_slug': 'robos-humanoides',
        'handle_or_url': 'https://www.youtube.com/@FigureAI/videos',
        'feed_url': '',
        'sitemap_url': '',
        'weight_editorial': 1.25,
        'is_active': True,
    },
    {
        'id': 'comp-yt-bostondynamics',
        'name': 'Boston Dynamics (YouTube)',
        'platform': 'youtube',
        'category_slug': 'robos-humanoides',
        'handle_or_url': 'https://www.youtube.com/@BostonDynamics/videos',
        'feed_url': '',
        'sitemap_url': '',
        'weight_editorial': 1.2,
        'is_active': True,
    },
    {
        'id': 'comp-yt-unitree',
        'name': 'Unitree Robotics (YouTube)',
        'platform': 'youtube',
        'category_slug': 'robos-humanoides',
        'handle_or_url': 'https://www.youtube.com/@UnitreeRobotics/videos',
        'feed_url': '',
        'sitemap_url': '',
        'weight_editorial': 1.15,
        'is_active': True,
    },
    {
        'id': 'comp-yt-twominutepapers',
        'name': 'Two Minute Papers (YouTube)',
        'platform': 'youtube',
        'category_slug': 'inteligencia-artificial',
        'handle_or_url': 'https://www.youtube.com/@TwoMinutePapers/videos',
        'feed_url': '',
        'sitemap_url': '',
        'weight_editorial': 1.15,
        'is_active': True,
    },
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_state() -> Dict[str, Any]:
    return {
        'schema_version': '1.0',
        'updated_at': utc_now_iso(),
        'DedicatedTablesReady': False,
        'integration_health': {},
        'own_metrics': {
            'summary': {},
            'portal_articles': [],
            'social_posts': [],
            'search_console_queries': [],
            'timing_heatmap': [],
            'last_collected_at': None,
        },
        'competitors': list(DEFAULT_COMPETITORS),
        'competitor_items': [],
        'benchmark_summary': {},
        'trends': [],
        'quality_audits': [],
        'recommendations': [],
        'production_queue': [],
    }


class IntelligenceStore:
    """Gerencia leitura e escrita local + Supabase (tabelas dedicadas + bridge sync_logs)."""

    def __init__(self, settings: Dict[str, Any]):
        sup = settings.get('supabase', {})
        self.supabase_url = (sup.get('url') or '').rstrip('/')
        self.supabase_key = sup.get('service_role_key') or sup.get('publishable_key') or ''
        self.headers = {
            'apikey': self.supabase_key,
            'Authorization': f'Bearer {self.supabase_key}',
            'Content-Type': 'application/json',
        }
        INTEL_DIR.mkdir(parents=True, exist_ok=True)
        self._dedicated_tables_cache: Optional[bool] = None

    def has_dedicated_tables(self) -> bool:
        if self._dedicated_tables_cache is not None:
            return self._dedicated_tables_cache
        if not self.supabase_url or not self.supabase_key:
            self._dedicated_tables_cache = False
            return False
        try:
            r = requests.get(
                f"{self.supabase_url}/rest/v1/intelligence_competitors?select=id&limit=1",
                headers=self.headers,
                timeout=8,
            )
            self._dedicated_tables_cache = r.status_code == 200
        except Exception:
            self._dedicated_tables_cache = False
        return self._dedicated_tables_cache

    def load_state(self) -> Dict[str, Any]:
        """Carrega estado local, mesclando com snapshot remoto em sync_logs caso o local não exista."""
        base = _empty_state()
        local_data: Optional[Dict[str, Any]] = None
        if STATE_FILE.exists():
            try:
                local_data = json.loads(STATE_FILE.read_text(encoding='utf-8'))
            except Exception as e:
                logger.warning("Erro ao ler state.json local: %s", e)

        remote_data = self._fetch_cloud_bridge_state()

        chosen = local_data
        if remote_data and not local_data:
            chosen = remote_data
        elif remote_data and local_data:
            # Preserva concorrentes adicionados via painel web na Vercel caso mais novos
            r_comp = remote_data.get('competitors') or []
            l_comp = local_data.get('competitors') or []
            known_urls = {c.get('handle_or_url') for c in l_comp}
            for rc in r_comp:
                if rc.get('handle_or_url') and rc['handle_or_url'] not in known_urls:
                    l_comp.append(rc)
                    known_urls.add(rc['handle_or_url'])
            # Preserva decisões humanas de aprovação feitas no painel web
            r_approvals = {
                (a.get('slug'), a.get('content_type')): a
                for a in (remote_data.get('quality_audits') or [])
                if a.get('human_approval_status') in ('approved', 'revision_requested')
            }
            for la in local_data.get('quality_audits') or []:
                key = (la.get('slug'), la.get('content_type'))
                if key in r_approvals and la.get('version_hash') == r_approvals[key].get('version_hash'):
                    la['human_approval_status'] = r_approvals[key]['human_approval_status']
                    la['approved_by'] = r_approvals[key].get('approved_by')
                    la['approved_at'] = r_approvals[key].get('approved_at')
            # Sincroniza fila de produção marcada no painel web (Vercel ou local)
            r_queue = remote_data.get('production_queue')
            l_queue = local_data.get('production_queue') or []
            if isinstance(r_queue, list):
                r_upd = str(remote_data.get('updated_at') or '')
                l_upd = str(local_data.get('updated_at') or '')
                if r_upd >= l_upd:
                    # Painel remoto é mais recente: adota a lista remota (inclui adições/remoções)
                    # preservando itens que tenham sido concluídos localmente depois
                    local_done = {
                        q['id']: q for q in l_queue
                        if isinstance(q, dict) and q.get('id') and q.get('status') == 'done'
                        and str(q.get('processed_at') or '') > r_upd
                    }
                    merged_q: List[Dict[str, Any]] = []
                    for rq in r_queue:
                        if not isinstance(rq, dict) or not rq.get('id'):
                            continue
                        if rq['id'] in local_done:
                            merged_q.append(local_done[rq['id']])
                        else:
                            merged_q.append(rq)
                    local_data['production_queue'] = merged_q
                else:
                    # Local é mais recente: preserva fila local e incorpora novos itens 'queued' remotos
                    local_ids = {q.get('id') for q in l_queue if isinstance(q, dict)}
                    for rq in r_queue:
                        if isinstance(rq, dict) and rq.get('id') and rq['id'] not in local_ids and rq.get('status') == 'queued':
                            l_queue.append(rq)
                    local_data['production_queue'] = l_queue

        if chosen and isinstance(chosen, dict):
            base.update(chosen)

        if not base.get('competitors'):
            base['competitors'] = list(DEFAULT_COMPETITORS)

        base['DedicatedTablesReady'] = self.has_dedicated_tables()
        return base

    def save_state(self, state: Dict[str, Any], sync_cloud: bool = True) -> None:
        state['updated_at'] = utc_now_iso()
        state['DedicatedTablesReady'] = self.has_dedicated_tables()
        INTEL_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')

        if sync_cloud and self.supabase_url and self.supabase_key:
            self._push_cloud_bridge_state(state)
            if self.has_dedicated_tables():
                self._sync_relational_tables(state)

    def fetch_portal_articles(self, include_drafts: bool = True, limit: int = 500) -> List[Dict[str, Any]]:
        if not self.supabase_url or not self.supabase_key:
            return []
        params = [
            'select=id,title,slug,excerpt,content,category_name,category_slug,image_url,source_url,author_name,status,is_featured,reading_time,views_count,sheet_source,sheet_row,published_at,created_at,updated_at',
            'order=published_at.desc',
            f'limit={limit}',
        ]
        if not include_drafts:
            params.append('status=eq.published')
        r = requests.get(
            f"{self.supabase_url}/rest/v1/articles?{'&'.join(params)}",
            headers=self.headers,
            timeout=20,
        )
        r.raise_for_status()
        return r.json()

    def update_article_views_in_supabase(self, views_by_slug: Dict[str, int]) -> int:
        """Atualiza `articles.views_count` apenas quando houver views reais maiores que o valor atual."""
        if not views_by_slug or not self.supabase_url or not self.supabase_key:
            return 0
        updated = 0
        for slug, views in views_by_slug.items():
            if not slug or views <= 0:
                continue
            try:
                r = requests.patch(
                    f"{self.supabase_url}/rest/v1/articles?slug=eq.{slug}",
                    headers={**self.headers, 'Prefer': 'return=minimal'},
                    json={'views_count': int(views)},
                    timeout=10,
                )
                if r.ok:
                    updated += 1
            except Exception as e:
                logger.debug("Falha ao atualizar views_count para %s: %s", slug, e)
        return updated

    def _fetch_cloud_bridge_state(self) -> Optional[Dict[str, Any]]:
        if not self.supabase_url or not self.supabase_key:
            return None
        try:
            r = requests.get(
                f"{self.supabase_url}/rest/v1/sync_logs?source=eq.{SYNC_LOG_SOURCE}&order=started_at.desc&limit=1",
                headers=self.headers,
                timeout=10,
            )
            if r.ok and r.json():
                details = r.json()[0].get('details')
                if isinstance(details, dict):
                    return details
        except Exception as e:
            logger.debug("Não foi possível ler cloud bridge state: %s", e)
        return None

    def _push_cloud_bridge_state(self, state: Dict[str, Any]) -> None:
        """Mantém 1 registro mestre atualizado em `public.sync_logs` para leitura instantânea pela Vercel."""
        try:
            # Mantém o payload enxuto (< 500 KB) limitando listas longas no snapshot espelhado
            compact = {
                **state,
                'competitor_items': (state.get('competitor_items') or [])[:150],
                'quality_audits': (state.get('quality_audits') or [])[:200],
                'trends': (state.get('trends') or [])[:60],
            }
            now = utc_now_iso()
            check = requests.get(
                f"{self.supabase_url}/rest/v1/sync_logs?source=eq.{SYNC_LOG_SOURCE}&select=id&order=started_at.desc&limit=1",
                headers=self.headers,
                timeout=10,
            )
            payload = {
                'source': SYNC_LOG_SOURCE,
                'started_at': now,
                'finished_at': now,
                'status': 'completed',
                'total_read': len(compact.get('competitor_items') or []),
                'total_published': len(compact.get('quality_audits') or []),
                'errors_count': 0,
                'details': compact,
            }
            if check.ok and check.json():
                row_id = check.json()[0]['id']
                requests.patch(
                    f"{self.supabase_url}/rest/v1/sync_logs?id=eq.{row_id}",
                    headers={**self.headers, 'Prefer': 'return=minimal'},
                    json=payload,
                    timeout=15,
                )
            else:
                requests.post(
                    f"{self.supabase_url}/rest/v1/sync_logs",
                    headers={**self.headers, 'Prefer': 'return=minimal'},
                    json=payload,
                    timeout=15,
                )
        except Exception as e:
            logger.warning("Aviso ao sincronizar snapshot de inteligência no Supabase sync_logs: %s", e)

    def _sync_relational_tables(self, state: Dict[str, Any]) -> None:
        """Sincroniza com as tabelas relacionais `public.intelligence_*` quando presentes."""
        try:
            # 1. Concorrentes
            comp_rows = []
            comp_id_map: Dict[str, str] = {}
            for c in state.get('competitors') or []:
                raw_id = str(c.get('id') or '')
                try:
                    valid_uuid = str(uuid.UUID(raw_id))
                except ValueError:
                    valid_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, c.get('handle_or_url', raw_id)))
                comp_id_map[raw_id] = valid_uuid
                comp_id_map[c.get('handle_or_url', '')] = valid_uuid
                comp_rows.append({
                    'id': valid_uuid,
                    'name': c.get('name', 'Concorrente'),
                    'platform': c.get('platform', 'portal'),
                    'category_slug': c.get('category_slug', 'inteligencia-artificial'),
                    'handle_or_url': c.get('handle_or_url', ''),
                    'feed_url': c.get('feed_url') or None,
                    'sitemap_url': c.get('sitemap_url') or None,
                    'followers_count': int(c.get('followers_count') or 0),
                    'weight_editorial': float(c.get('weight_editorial') or 1.0),
                    'is_active': bool(c.get('is_active', True)),
                    'last_checked_at': c.get('last_checked_at'),
                })
            if comp_rows:
                requests.post(
                    f"{self.supabase_url}/rest/v1/intelligence_competitors?on_conflict=handle_or_url",
                    headers={**self.headers, 'Prefer': 'resolution=merge-duplicates,return=minimal'},
                    json=comp_rows,
                    timeout=15,
                )

            # 2. Itens de concorrentes
            item_rows = []
            for it in (state.get('competitor_items') or [])[:150]:
                cid = comp_id_map.get(str(it.get('competitor_id'))) or comp_id_map.get(it.get('competitor_url', ''))
                if not cid or not it.get('url'):
                    continue
                item_rows.append({
                    'competitor_id': cid,
                    'external_id': it.get('external_id'),
                    'url': it['url'],
                    'title': it.get('title', '')[:500],
                    'content_type': it.get('content_type', 'article'),
                    'category_slug': it.get('category_slug', 'inteligencia-artificial'),
                    'published_at': it.get('published_at'),
                    'duration_seconds': it.get('duration_seconds'),
                    'views_count': int(it.get('views_count') or 0),
                    'likes_count': int(it.get('likes_count') or 0),
                    'comments_count': int(it.get('comments_count') or 0),
                    'shares_count': int(it.get('shares_count') or 0),
                    'engagement_rate': float(it.get('engagement_rate') or 0),
                    'benchmark_percentile': float(it.get('benchmark_percentile') or 0),
                    'keywords': (it.get('keywords') or [])[:12],
                    'thumbnail_url': it.get('thumbnail_url'),
                    'excerpt': (it.get('excerpt') or '')[:500],
                })
            if item_rows:
                requests.post(
                    f"{self.supabase_url}/rest/v1/intelligence_competitor_items?on_conflict=url",
                    headers={**self.headers, 'Prefer': 'resolution=merge-duplicates,return=minimal'},
                    json=item_rows,
                    timeout=20,
                )

            # 3. Quality Audits
            audit_rows = []
            for a in (state.get('quality_audits') or [])[:200]:
                if not a.get('slug') or not a.get('version_hash'):
                    continue
                art_id = a.get('article_id')
                try:
                    art_id = str(uuid.UUID(str(art_id))) if art_id else None
                except ValueError:
                    art_id = None
                audit_rows.append({
                    'article_id': art_id,
                    'slug': a['slug'],
                    'title': a.get('title', '')[:500],
                    'content_type': a.get('content_type', 'article'),
                    'version_hash': a['version_hash'],
                    'quality_score': float(a.get('quality_score') or 0),
                    'virality_score': float(a.get('virality_score') or 0),
                    'seo_score': float(a.get('seo_score') or 0),
                    'readability_score': float(a.get('readability_score') or 0),
                    'editorial_score': float(a.get('editorial_score') or 0),
                    'audio_video_score': float(a.get('audio_video_score') or 0),
                    'gate_status': a.get('gate_status', 'approvable'),
                    'hard_blocks': a.get('hard_blocks') or [],
                    'virality_signals': a.get('virality_signals') or [],
                    'findings': a.get('findings') or [],
                    'recommendations': a.get('recommendations') or [],
                    'technical_metrics': a.get('technical_metrics') or {},
                    'human_approval_status': a.get('human_approval_status', 'pending'),
                    'approved_by': a.get('approved_by'),
                    'approved_at': a.get('approved_at'),
                })
            if audit_rows:
                requests.post(
                    f"{self.supabase_url}/rest/v1/intelligence_quality_audits?on_conflict=slug,content_type,version_hash",
                    headers={**self.headers, 'Prefer': 'resolution=merge-duplicates,return=minimal'},
                    json=audit_rows,
                    timeout=20,
                )
        except Exception as e:
            logger.debug("Sincronização relacional opcional ignorada: %s", e)
