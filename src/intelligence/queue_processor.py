"""
Processador da Fila de Produção do AI Content Intelligence.

Consome oportunidades marcadas pelo editor no painel `/futuroadmin/inteligencia`
(Content Gaps, recomendações de repurpose, destaques virais dos concorrentes e
otimizações AdSense do Quality Gate), sincronizadas via Supabase Cloud Bridge (`sync_logs`),
e executa localmente:
1. Tradução/editorialização automática de manchetes em inglês ou genéricas para PT-BR;
2. Geração ou otimização AdSense de artigos via Ollama (`gemma4:12b`);
3. Hospedagem local da imagem de capa (`public/images/articles/...` ou capa editorial);
4. Publicação/atualização no Supabase (`published` ou `draft`, preservando datas/slug em otimizações);
5. Opcionalmente, geração e distribuição de vídeo 9:16 nas redes sociais (`main_social`).
"""

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import requests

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
    'saude-biotec': 'Saúde & Biotec',
    'saude-e-biotec': 'Saúde & Biotec',
    'exploracao-espacial': 'Exploração Espacial',
    'foguetes-espaco': 'Exploração Espacial',
    'startups-futuro': 'Startups & Futuro',
    'startups-e-futuro': 'Startups & Futuro',
}

PT_MARKERS = (
    ' para ', ' com ', ' como ', ' sobre ', ' dos ', ' das ', ' nos ', ' nas ', ' pela ', ' pelo ',
    ' robô', ' robôs', ' inteligência ', ' inteligência', ' brasil', ' empresas', ' futuro', ' tecnologia',
    ' lançamento', ' revela ', ' lança ', ' aponta ', ' supera ', ' cria ', ' pode ', ' está ',
)


def _needs_portuguese_headline(text: str) -> bool:
    """Detecta se o tópico/título está em inglês, curto demais ou genérico e precisa virar manchete PT-BR."""
    t = (text or '').strip()
    if len(t) < 38:
        return True
    low = f" {t.lower()} "
    has_pt_accent = bool(re.search(r'[áàâãéêíóôõúç]', low))
    has_pt_marker = any(m in low for m in PT_MARKERS)
    if has_pt_accent or has_pt_marker:
        return False
    # Sem acentos nem marcadores PT-BR -> provavelmente título em inglês
    return True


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


def _fetch_article_by_slug(store: IntelligenceStore, slug: str) -> Optional[Dict[str, Any]]:
    if not store.supabase_url or not store.supabase_key or not slug:
        return None
    try:
        r = requests.get(
            f"{store.supabase_url}/rest/v1/articles?slug=eq.{slug}&select=*&limit=1",
            headers=store.headers,
            timeout=15,
        )
        if r.status_code == 200:
            rows = r.json() or []
            return rows[0] if rows else None
    except Exception as err:
        logger.warning("Erro ao buscar artigo '%s' no Supabase: %s", slug, err)
    return None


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
        'articles_optimized': 0,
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
        num_predict=ollama_cfg.get('num_predict', 2400),
        system_prompt=ollama_cfg.get('system_prompt', ''),
    )
    ollama_ok = ollama.is_available()

    social_tokens_exists = (BASE_DIR / 'data' / 'social_tokens.json').exists()

    for idx, item in enumerate(pending[:max(1, max_items)], start=1):
        source_kind = str(item.get('source_kind') or 'trend_gap').strip()
        topic = str(item.get('topic') or 'Oportunidade Editorial').strip()
        cat_slug = str(item.get('category_slug') or 'inteligencia-artificial').strip()
        cat_name = CATEGORY_NAMES.get(cat_slug, 'Inteligência Artificial')
        publish_mode = 'draft' if item.get('publish_mode') == 'draft' else 'published'
        target_article = bool(item.get('target_article', True))
        target_social = bool(item.get('target_social', source_kind != 'quality_optimize')) and not skip_social
        related_slug = (item.get('related_slug') or '').strip()

        logger.info("=" * 56)
        logger.info(
            "[Fila %d/%d] [%s] '%s' (modo=%s | social=%s)",
            idx, min(len(pending), max_items), source_kind, topic, publish_mode, target_social,
        )

        item_res: Dict[str, Any] = {'id': item.get('id'), 'topic': topic, 'status': 'ok'}

        try:
            # Caso 0: Otimização AdSense de artigo existente (preserva slug, URL e published_at)
            if source_kind == 'quality_optimize' and related_slug:
                existing = _fetch_article_by_slug(store, related_slug)
                if not existing:
                    raise RuntimeError(f"Artigo '{related_slug}' não encontrado no Supabase para otimização.")
                if not ollama_ok:
                    raise RuntimeError("Ollama offline — necessário para otimização editorial AdSense.")

                orig_title = str(existing.get('title') or topic).strip()
                orig_html = str(existing.get('content') or '')
                orig_cat_slug = existing.get('category_slug') or cat_slug
                orig_cat_name = existing.get('category_name') or CATEGORY_NAMES.get(orig_cat_slug, cat_name)

                new_title = orig_title
                if _needs_portuguese_headline(orig_title):
                    pt_title = ollama.generate_editorial_headline(orig_title, orig_html[:1400], orig_cat_name)
                    if pt_title:
                        logger.info("📝 Manchete editorializada para PT-BR: '%s' -> '%s'", orig_title, pt_title)
                        new_title = pt_title

                if dry_run:
                    logger.info("[DRY RUN] Otimizaria artigo existente '/noticia/%s' ('%s').", related_slug, new_title)
                    item_res['status'] = 'dry_run'
                    item_res['slug'] = related_slug
                    report['items'].append(item_res)
                    continue

                optimized_html = ollama.optimize_article_for_adsense(
                    title=new_title,
                    current_html=orig_html,
                    findings=item.get('findings') or [],
                    category_name=orig_cat_name,
                )
                if not optimized_html:
                    raise RuntimeError("Ollama não retornou HTML otimizado válido.")

                from bs4 import BeautifulSoup
                plain_lead = BeautifulSoup(optimized_html, 'html.parser').get_text(' ', strip=True)
                updated_article = {
                    'title': new_title,
                    'slug': related_slug,
                    'excerpt': condense_lead_excerpt(plain_lead, 120, 165),
                    'content': optimized_html,
                    'category_name': orig_cat_name,
                    'category_slug': orig_cat_slug,
                    'image_url': existing.get('image_url') or '',
                    'source_url': existing.get('source_url') or '',
                    'author_name': existing.get('author_name') or author_name,
                    'author_role': existing.get('author_role') or author_role,
                    'status': existing.get('status') or publish_mode,
                    'is_featured': bool(existing.get('is_featured', False)),
                    'sheet_source': existing.get('sheet_source') or 'intelligence_adsense_opt',
                    'sheet_row': existing.get('sheet_row') or 0,
                    'published_at': existing.get('published_at') or datetime.now().astimezone().isoformat(),
                    'created_at': existing.get('created_at') or datetime.now().astimezone().isoformat(),
                }
                pub_result = publisher.publish_article(updated_article, preserve_dates=True)
                if not pub_result:
                    raise RuntimeError("Falha ao atualizar artigo otimizado no Supabase.")

                article_url = f"{portal_base_url}/noticia/{related_slug}"
                report['articles_optimized'] += 1
                item['status'] = 'done'
                item['processed_at'] = utc_now_iso()
                item['result_slug'] = related_slug
                item['result_article_url'] = article_url
                item['error_message'] = None
                report['processed'] += 1
                item_res['slug'] = related_slug
                item_res['url'] = article_url
                report['items'].append(item_res)
                logger.info("✅ Artigo otimizado para AdSense (preservando URL/data): %s", article_url)
                store.save_state(state, sync_cloud=not local_only)
                continue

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

            # Traduz/editorializa manchetes em inglês ou genéricas para PT-BR forte (SEO/Discover)
            final_title = topic
            if ollama_ok and _needs_portuguese_headline(topic):
                pt_headline = ollama.generate_editorial_headline(
                    topic=topic,
                    briefing=briefing,
                    category_name=cat_name,
                )
                if pt_headline:
                    logger.info("📝 Manchete traduzida/editorializada: '%s' -> '%s'", topic, pt_headline)
                    final_title = pt_headline

            slug = slugify(final_title)
            if not slug or len(slug) < 8:
                slug = f"oportunidade-{datetime.now().strftime('%Y%m%d%H%M%S')}"

            content = ''
            if ollama_ok:
                logger.info("Gerando artigo completo via Ollama (%s) para '%s'...", ollama.model, final_title)
                generated = ollama.generate_summary(title=final_title, content=briefing, link=primary_url)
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
            from bs4 import BeautifulSoup
            plain_excerpt_src = BeautifulSoup(content, 'html.parser').get_text(' ', strip=True)
            article_data = {
                'title': final_title,
                'slug': slug,
                'excerpt': condense_lead_excerpt(plain_excerpt_src or item.get('suggested_angle') or briefing, 120, 165),
                'content': content,
                'category_name': cat_name,
                'category_slug': cat_slug,
                'image_url': image_url,
                'source_url': primary_url,
                'author_name': author_name,
                'author_role': author_role,
                'status': publish_mode,
                'is_featured': False,
                'sheet_source': f"intelligence_queue:{source_kind}",
                'sheet_row': 0,
                'published_at': now_iso,
                'created_at': now_iso,
            }

            if dry_run:
                logger.info("[DRY RUN] Publicaria artigo '%s' (/noticia/%s | status=%s)", final_title, slug, publish_mode)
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
