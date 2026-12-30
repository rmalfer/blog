"""
Processador da Fila de Produção do AI Content Intelligence.

Consome oportunidades marcadas pelo editor no painel `/futuroadmin/inteligencia`
(Content Gaps, recomendações de repurpose e destaques virais dos concorrentes),
sincronizadas via Supabase Cloud Bridge (`sync_logs`), e executa localmente:
1. Geração de artigo editorial em português via Ollama (`gemma4:12b`);
2. Hospedagem local da imagem de capa (`public/images/articles/...` ou capa editorial);
3. Publicação no Supabase (como `published` ou `draft`, conforme escolha no painel);
4. Opcionalmente, geração e distribuição de vídeo 9:16 nas redes sociais (`main_social`).
"""

from datetime import datetime
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..image_fetcher import fetch_main_image
from ..ollama_client import OllamaClient
from ..pipeline_supabase import condense_lead_excerpt
from ..supabase_publisher import SupabasePublisher, slugify
from .store import IntelligenceStore, utc_now_iso

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent

CATEGORY_NAMES = {
    'inteligencia-artificial': 'Inteligência Artificial',
    'robos-humanoides': 'Robôs Humanoides',
    'saude-e-biotec': 'Saúde & Biotec',
    'startups-e-futuro': 'Startups & Futuro',
}


def _extract_reference_text(url: str) -> str:
    """Tenta extrair texto de referência da URL fonte usando trafilatura (zero-token)."""
    if not url or not url.startswith('http'):
        return ''
    if any(dom in url.lower() for dom in ('youtube.com', 'youtu.be', 'tiktok.com', 'instagram.com')):
        return ''
    try:
        import trafilatura

        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            extracted = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
            if extracted:
                return extracted.strip()[:2800]
    except Exception as err:
        logger.debug("Aviso ao extrair contexto de %s: %s", url, err)
    return ''


def _build_briefing(item: Dict[str, Any]) -> tuple[str, str]:
    """Monta texto-base e URL principal a partir das evidências da oportunidade."""
    topic = str(item.get('topic') or '').strip()
    angle = str(item.get('suggested_angle') or '').strip()
    evidence = item.get('evidence') or []

    primary_url = ''
    evidence_lines: List[str] = []
    ref_body = ''

    for ev in evidence:
        if not isinstance(ev, dict):
            continue
        src = str(ev.get('source') or '').strip()
        title = str(ev.get('title') or '').strip()
        url = str(ev.get('url') or '').strip()
        views = ev.get('views')
        if url and not primary_url:
            primary_url = url
        if url and not ref_body:
            ref_body = _extract_reference_text(url)
        v_note = f" ({int(views):,} views)" if isinstance(views, (int, float)) and views > 0 else ''
        if title:
            evidence_lines.append(f"- [{src}]{v_note}: {title}" + (f" ({url})" if url else ""))

    parts = [f"Tema em alta: {topic}."]
    if angle:
        parts.append(f"Enfoque editorial sugerido: {angle}")
    if evidence_lines:
        parts.append("Fontes e referências detectadas:\n" + "\n".join(evidence_lines))
    if ref_body:
        parts.append("Contexto extraído da fonte principal:\n" + ref_body)

    return "\n\n".join(parts), primary_url


def process_production_queue(
    settings: Dict[str, Any],
    max_items: int = 3,
    dry_run: bool = False,
    local_only: bool = False,
    skip_social: bool = False,
) -> Dict[str, Any]:
    """
    Processa até `max_items` oportunidades com status='queued' na fila de produção.
    """
    store = IntelligenceStore(settings)
    state = store.load_state()
    queue: List[Dict[str, Any]] = state.get('production_queue') or []
    pending = [q for q in queue if isinstance(q, dict) and q.get('status') == 'queued']

    report: Dict[str, Any] = {
        'total_queued': len(pending),
        'processed': 0,
        'articles_created': 0,
        'social_triggered': 0,
        'errors': 0,
        'items': [],
    }

    if not pending:
        logger.info("Fila de oportunidades do AI Content Intelligence está vazia. Nada a processar.")
        return report

    portal_cfg = settings.get('portal', {})
    portal_base_url = portal_cfg.get('base_url', 'https://umfuturoproximo.com.br').rstrip('/')
    author_name = portal_cfg.get('author_name', 'Riccardo Malfer')
    author_role = portal_cfg.get('author_role', 'Editor & Especialista em IA')

    sup_cfg = settings.get('supabase', {})
    api_key = sup_cfg.get('service_role_key') or sup_cfg.get('publishable_key') or ''
    publisher = SupabasePublisher(
        url=sup_cfg.get('url', ''),
        key=api_key,
        portal_base_url=portal_base_url,
    )

    ollama_cfg = settings.get('ollama', {})
    ollama = OllamaClient(
        base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
        model=ollama_cfg.get('model', 'gemma4:12b'),
        temperature=ollama_cfg.get('temperature', 0.7),
        num_predict=ollama_cfg.get('num_predict', 2048),
        system_prompt=ollama_cfg.get('system_prompt', ''),
    )
    ollama_ok = ollama.is_available()

    social_tokens_exists = (BASE_DIR / 'data' / 'social_tokens.json').exists()

    for idx, item in enumerate(pending[:max(1, max_items)], start=1):
        topic = str(item.get('topic') or 'Oportunidade Editorial').strip()
        cat_slug = str(item.get('category_slug') or 'inteligencia-artificial').strip()
        cat_name = CATEGORY_NAMES.get(cat_slug, 'Inteligência Artificial')
        publish_mode = 'draft' if item.get('publish_mode') == 'draft' else 'published'
        target_article = bool(item.get('target_article', True))
        target_social = bool(item.get('target_social', True)) and not skip_social
        related_slug = (item.get('related_slug') or '').strip()

        logger.info("=" * 56)
        logger.info("[Fila %d/%d] Processando: '%s' (modo=%s | social=%s)", idx, min(len(pending), max_items), topic, publish_mode, target_social)

        item_res: Dict[str, Any] = {'id': item.get('id'), 'topic': topic, 'status': 'ok'}

        try:
            # Caso 1: Recomendação de repurpose para matéria que já existe no portal
            if related_slug and not target_article:
                if dry_run:
                    logger.info("[DRY RUN] Dispararia vídeo social para matéria existente: %s", related_slug)
                    item_res['status'] = 'dry_run'
                    report['items'].append(item_res)
                    continue

                if social_tokens_exists:
                    from ..social.pipeline_social import run_social_pipeline

                    run_social_pipeline(settings=settings, slug=related_slug, max_items=1)
                    report['social_triggered'] += 1

                item['status'] = 'done'
                item['processed_at'] = utc_now_iso()
                item['result_slug'] = related_slug
                item['result_article_url'] = f"{portal_base_url}/noticia/{related_slug}"
                item['error_message'] = None
                report['processed'] += 1
                item_res['slug'] = related_slug
                item_res['url'] = item['result_article_url']
                report['items'].append(item_res)
                store.save_state(state, sync_cloud=not local_only)
                continue

            # Caso 2: Nova matéria a partir de Content Gap ou Post Viral de Concorrente
            briefing, primary_url = _build_briefing(item)
            slug = slugify(topic)
            if not slug:
                slug = f"oportunidade-{datetime.now().strftime('%Y%m%d%H%M%S')}"

            content = ''
            if ollama_ok:
                logger.info("Gerando artigo completo via Ollama (%s) para '%s'...", ollama.model, topic)
                generated = ollama.generate_summary(title=topic, content=briefing, link=primary_url)
                if generated:
                    content = generated
                    logger.info("✅ Artigo gerado (%d caracteres).", len(content))

            if not content:
                content = "".join(f"<p>{p.strip()}</p>" for p in briefing.split("\n\n") if p.strip())
            elif '<p>' not in content and '<div' not in content:
                content = "".join(f"<p>{p.strip()}</p>" for p in content.split("\n\n") if p.strip())

            image_url = fetch_main_image(
                primary_url,
                slug=slug,
                category_slug=cat_slug,
                host_locally=True,
            ) or ''

            now_iso = datetime.now().astimezone().isoformat()
            article_data = {
                'title': topic,
                'slug': slug,
                'excerpt': condense_lead_excerpt(item.get('suggested_angle') or briefing, 120, 160),
                'content': content,
                'category_name': cat_name,
                'category_slug': cat_slug,
                'image_url': image_url,
                'source_url': primary_url,
                'author_name': author_name,
                'author_role': author_role,
                'status': publish_mode,
                'is_featured': False,
                'sheet_source': f"intelligence_queue:{item.get('source_kind', 'trend_gap')}",
                'sheet_row': 0,
                'published_at': now_iso,
                'created_at': now_iso,
            }

            if dry_run:
                logger.info("[DRY RUN] Publicaria artigo '%s' (/noticia/%s | status=%s)", topic, slug, publish_mode)
                item_res['status'] = 'dry_run'
                item_res['slug'] = slug
                report['items'].append(item_res)
                continue

            pub_result = publisher.publish_article(article_data, preserve_dates=False)
            if not pub_result:
                raise RuntimeError("Falha ao gravar artigo no Supabase.")

            article_url = pub_result.get('url') or f"{portal_base_url}/noticia/{slug}"
            report['articles_created'] += 1
            logger.info("✅ Artigo salvo no Supabase (%s): %s", publish_mode, article_url)

            # Se marcado para gerar vídeo social e artigo publicado, gera/publica agora
            if target_social and publish_mode == 'published' and social_tokens_exists:
                try:
                    from ..social.pipeline_social import run_social_pipeline

                    logger.info("🎬 Gerando e publicando vídeo social para '%s'...", slug)
                    run_social_pipeline(settings=settings, slug=slug, max_items=1)
                    report['social_triggered'] += 1
                except Exception as soc_err:
                    logger.warning("⚠️ Artigo criado, mas houve aviso na etapa social de '%s': %s", slug, soc_err)

            item['status'] = 'done'
            item['processed_at'] = utc_now_iso()
            item['result_slug'] = slug
            item['result_article_url'] = article_url
            item['error_message'] = None
            report['processed'] += 1
            item_res['slug'] = slug
            item_res['url'] = article_url
            report['items'].append(item_res)

        except Exception as err:
            logger.error("❌ Erro ao processar item '%s': %s", topic, err)
            item['status'] = 'error'
            item['error_message'] = str(err)[:280]
            report['errors'] += 1
            item_res['status'] = 'error'
            item_res['error'] = str(err)
            report['items'].append(item_res)

        store.save_state(state, sync_cloud=not local_only)

    return report
