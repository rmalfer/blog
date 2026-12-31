#!/usr/bin/env python3
"""
CLI do AI Content Intelligence — Portal Um Futuro Próximo (@umfuturoproximonews).

Executa localmente com ZERO consumo de tokens pagos:
- Coleta métricas próprias (Portal Supabase, GA4, Search Console, Instagram Graph API e TikTok API).
- Monitora concorrentes e tendências (RSS, Sitemaps XML, YouTube/Shorts via yt-dlp e Google Trends BR).
- Calcula Quality Score (0–100) e os 11 Sinais da Pontuação Viral (texto, SEO, áudio FFmpeg LUFS e vídeo OpenCV).
- Sincroniza tudo com o Supabase para visualização imediata em `/futuroadmin`.

Exemplos:
  python main_intelligence.py status
  python main_intelligence.py run
  python main_intelligence.py metrics
  python main_intelligence.py competitors --max 6
  python main_intelligence.py audit --limit 60
  python main_intelligence.py add-competitor --name "Canal X" --platform youtube --url "https://www.youtube.com/@..."
  python main_intelligence.py auth-google --ga4-property-id 123456789
"""

import argparse
import hashlib
import sys
from pathlib import Path
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from src.pipeline_supabase import load_settings, setup_logging
from src.intelligence.competitor_radar import run_competitor_radar
from src.intelligence.metrics_collector import run_google_analytics_oauth, run_own_metrics_collection
from src.intelligence.quality_engine import run_quality_audits
from src.intelligence.queue_processor import process_production_queue
from src.intelligence.store import IntelligenceStore
from src.intelligence.strategy_advisor import build_strategic_recommendations


def cmd_status(args):
    settings = load_settings(args.config)
    store = IntelligenceStore(settings)
    state = store.load_state()

    print("\n" + "=" * 68)
    print("🧠 STATUS DO AI CONTENT INTELLIGENCE — UM FUTURO PRÓXIMO")
    print("=" * 68)
    print(f"• Banco Supabase:      {'✅ Tabelas dedicadas ativas' if store.has_dedicated_tables() else '✅ Ativo via Cloud Bridge (sync_logs) — SQL dedicado opcional em supabase/schema_intelligence.sql'}")
    print(f"• Última atualização:  {state.get('updated_at', 'nunca')}")
    print(f"• Concorrentes ativos: {sum(1 for c in state.get('competitors', []) if c.get('is_active', True))} perfis/portais")
    print(f"• Itens de mercado:    {len(state.get('competitor_items', []))} coletados")
    print(f"• Trends / Gaps:       {len(state.get('trends', []))} oportunidades mapeadas")
    print(f"• Auditorias Quality:  {len(state.get('quality_audits', []))} peças avaliadas")

    print("\n🔌 Bibliotecas Locais Zero-Token:")
    for mod, label in [
        ('feedparser', 'RSS / Atom de Portais Concorrentes'),
        ('trafilatura', 'Extração Limpa de Artigos & Metadados'),
        ('yt_dlp', 'Métricas Públicas de Vídeo (YouTube/Shorts/TikTok)'),
        ('trendspy', 'Google Trends em Tempo Real (Brasil)'),
        ('yake', 'Extração Estatística de Keywords (PT/EN)'),
        ('textstat', 'Estatísticas de Legibilidade'),
        ('cv2', 'OpenCV (Nitidez, Contraste e Hook Visual)'),
        ('google.analytics.data_v1beta', 'Google Analytics 4 Data API'),
    ]:
        try:
            __import__(mod)
            print(f"   ✅ {label}")
        except ImportError:
            print(f"   ❌ {label} (ausente)")

    health = state.get('integration_health') or {}
    if health:
        print("\n📡 Saúde das Integrações:")
        for _k, h in health.items():
            icon = {'connected': '✅', 'partial': '🟡', 'not_configured': '⚪', 'error': '❌'}.get(h.get('status'), '❓')
            print(f"   {icon} {h.get('label')}: {h.get('detail')}")
    print("=" * 68 + "\n")
    return 0


def cmd_metrics(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    store = IntelligenceStore(settings)
    state = store.load_state()

    print("\n📊 COLETANDO MÉTRICAS PRÓPRIAS (PORTAL + GA4/GSC + INSTAGRAM + TIKTOK)...\n")
    res = run_own_metrics_collection(settings, store)
    state['integration_health'] = res['integration_health']
    state['own_metrics'] = res['own_metrics']
    state['recommendations'] = build_strategic_recommendations(state)
    store.save_state(state, sync_cloud=not args.local_only)

    s = res['own_metrics']['summary']
    print(f"   ✅ Artigos no Portal: {s.get('portal_published_articles', 0)} ativos ({s.get('portal_adsense_ready_800w', 0)} autorais 800w+)")
    print(f"   ✅ Posts Sociais Rastreados: {len(res['own_metrics']['social_posts'])} (IG Likes: {s.get('ig_likes_total', 0)} | Views IG: {s.get('ig_views_total', 0)})")
    print("   ✅ Sincronizado com o painel /futuroadmin!\n")
    return 0


def cmd_competitors(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    store = IntelligenceStore(settings)
    state = store.load_state()
    articles = store.fetch_portal_articles(include_drafts=True, limit=400)

    print("\n🕵️ EXECUTANDO RADAR LOCAL DE CONCORRENTES & GOOGLE TRENDS (ZERO TOKENS)...\n")
    radar = run_competitor_radar(
        competitors=state.get('competitors') or [],
        own_articles=articles,
        max_per_competitor=args.max,
    )
    state['competitors'] = radar['competitors']
    state['competitor_items'] = radar['competitor_items']
    state['benchmark_summary'] = radar['benchmark_summary']
    state['trends'] = radar['trends']
    state['recommendations'] = build_strategic_recommendations(state)
    store.save_state(state, sync_cloud=not args.local_only)

    gaps = sum(1 for t in radar['trends'] if not t.get('already_covered'))
    print(f"   ✅ Publicações de concorrentes analisadas: {len(radar['competitor_items'])}")
    print(f"   ✅ Mediana de views em vídeo no nicho:     {radar['benchmark_summary'].get('video_median_views', 0):,}".replace(',', '.'))
    print(f"   ✅ Oportunidades / Content Gaps inéditos:  {gaps} temas quentes detectados!\n")
    return 0


def cmd_audit(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    store = IntelligenceStore(settings)
    state = store.load_state()
    articles = store.fetch_portal_articles(include_drafts=True, limit=max(args.limit, 100))

    print("\n🛡️ AUDITANDO QUALIDADE EDITORIAL, SEO, ÁUDIO (LUFS) & VÍDEO (OPENCV)...\n")
    audits = run_quality_audits(
        articles=articles,
        trends=state.get('trends') or [],
        settings=settings,
        limit_articles=args.limit,
        with_ollama=args.with_ollama,
    )
    state['quality_audits'] = audits
    state['recommendations'] = build_strategic_recommendations(state)
    store.save_state(state, sync_cloud=not args.local_only)

    reels_a = [a for a in audits if a['content_type'] == 'reel']
    arts_a = [a for a in audits if a['content_type'] == 'article']
    avg_q = round(sum(a['quality_score'] for a in audits) / len(audits), 1) if audits else 0
    print(f"   ✅ {len(arts_a)} artigos e {len(reels_a)} Reels auditados | Média de Qualidade: {avg_q}/100")
    for r in reels_a[:5]:
        lufs = r.get('technical_metrics', {}).get('audio_lufs')
        lufs_txt = f"{lufs:.1f} LUFS" if isinstance(lufs, (int, float)) else "n/d"
        print(f"      🎬 [Reel] {r['title'][:54]} -> Quality {r['quality_score']} | Viral {r['virality_score']} | Áudio {lufs_txt}")
    print()
    return 0


def cmd_run_all(args):
    settings = load_settings(args.config)
    setup_logging(settings)
    store = IntelligenceStore(settings)
    state = store.load_state()

    print("\n" + "=" * 68)
    print("🚀 EXECUTANDO CICLO COMPLETO DE INTELIGÊNCIA (100% LOCAL / ZERO TOKENS)")
    print("=" * 68)

    print("\n[1/4] Coletando métricas próprias (Portal, GA4/GSC, Instagram e TikTok)...")
    m_res = run_own_metrics_collection(settings, store)
    state['integration_health'] = m_res['integration_health']
    state['own_metrics'] = m_res['own_metrics']

    articles = store.fetch_portal_articles(include_drafts=True, limit=400)

    print("[2/4] Varrendo concorrentes (RSS, Sitemaps, YouTube yt-dlp) e Google Trends...")
    radar = run_competitor_radar(
        competitors=state.get('competitors') or [],
        own_articles=articles,
        max_per_competitor=args.max_competitor_items,
    )
    state['competitors'] = radar['competitors']
    state['competitor_items'] = radar['competitor_items']
    state['benchmark_summary'] = radar['benchmark_summary']
    state['trends'] = radar['trends']

    print("[3/4] Executando Quality Gate & 11 Sinais de Viralidade (Texto, SEO, FFmpeg LUFS, OpenCV)...")
    audits = run_quality_audits(
        articles=articles,
        trends=state['trends'],
        settings=settings,
        limit_articles=args.audit_limit,
        with_ollama=args.with_ollama,
    )
    state['quality_audits'] = audits

    print("[4/4] Gerando recomendações estratégicas e sincronizando com Supabase...")
    state['recommendations'] = build_strategic_recommendations(state)
    store.save_state(state, sync_cloud=not args.local_only)

    s = state['own_metrics']['summary']
    gaps = sum(1 for t in state['trends'] if not t.get('already_covered'))
    avg_q = round(sum(a['quality_score'] for a in audits) / len(audits), 1) if audits else 0

    print("\n" + "=" * 68)
    print("✅ CICLO DE INTELIGÊNCIA CONCLUÍDO E SINCRONIZADO!")
    print("=" * 68)
    print(f"   • Artigos auditados / ativos:     {len(audits)} peças avaliadas (Nota média: {avg_q}/100)")
    print(f"   • Posts sociais monitorados:      {len(state['own_metrics']['social_posts'])} (IG Likes: {s.get('ig_likes_total', 0)})")
    print(f"   • Posts de concorrentes varridos: {len(state['competitor_items'])} itens")
    print(f"   • Content Gaps (pautas quentes):  {gaps} oportunidades inéditas")
    print(f"   • Recomendações acionáveis:       {len(state['recommendations'])} geradas para o /futuroadmin")
    print("=" * 68 + "\n")
    return 0


def cmd_add_competitor(args):
    settings = load_settings(args.config)
    store = IntelligenceStore(settings)
    state = store.load_state()

    cid = 'comp-' + hashlib.md5(args.url.strip().encode('utf-8')).hexdigest()[:10]
    new_comp = {
        'id': cid,
        'name': args.name.strip(),
        'platform': args.platform,
        'category_slug': args.category,
        'handle_or_url': args.url.strip(),
        'feed_url': (args.feed_url or '').strip(),
        'sitemap_url': (args.sitemap_url or '').strip(),
        'weight_editorial': 1.0,
        'is_active': True,
    }
    comps = [c for c in (state.get('competitors') or []) if c.get('handle_or_url') != new_comp['handle_or_url']]
    comps.append(new_comp)
    state['competitors'] = comps
    store.save_state(state, sync_cloud=True)
    print(f"\n✅ Concorrente adicionado e salvo: [{args.platform.upper()}] {args.name} ({args.url})\n")
    return 0


def cmd_process_queue(args):
    settings = load_settings(args.config)
    setup_logging(settings)

    print("\n" + "=" * 68)
    print("🚀 PROCESSANDO FILA DE OPORTUNIDADES MARCADAS NO /futuroadmin")
    print("=" * 68)
    rep = process_production_queue(
        settings=settings,
        max_items=args.max,
        dry_run=args.dry_run,
        local_only=args.local_only,
        skip_social=args.skip_social,
    )
    print(f"   • Encontradas na fila:  {rep['total_queued']}")
    print(f"   • Processadas agora:    {rep['processed']}")
    print(f"   • Artigos criados:      {rep['articles_created']}")
    print(f"   • Artigos otimizados:   {rep.get('articles_optimized', 0)}")
    print(f"   • Vídeos sociais:       {rep['social_triggered']}")
    print(f"   • Erros:                {rep['errors']}")
    print("=" * 68 + "\n")
    return 0 if rep['errors'] == 0 else 1


def cmd_auth_google(args):
    cfg_path = Path(args.config) if args.config else Path(__file__).resolve().parent / 'config' / 'settings.yaml'
    if args.ga4_property_id and cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text(encoding='utf-8')) or {}
        raw.setdefault('intelligence', {})['ga4_property_id'] = str(args.ga4_property_id).strip()
        cfg_path.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding='utf-8')
        print(f"✅ GA4 Property ID ({args.ga4_property_id}) salvo em {cfg_path}!")

    print("\n🔑 Abrindo navegador para autorizar leitura gratuita do GA4 + Google Search Console...")
    print("   (Isso salva em data/token_analytics.json e NÃO altera o data/token.json das planilhas.)\n")
    tok_path = run_google_analytics_oauth()
    print(f"\n✅ Autenticação Analytics concluída! Token salvo em: {tok_path}\n")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description='AI Content Intelligence & Benchmark Local (Zero-Token) — Um Futuro Próximo'
    )
    sub = parser.add_subparsers(dest='command')

    p_st = sub.add_parser('status', help='Exibe status das bibliotecas zero-token, integrações e dados coletados')
    p_st.add_argument('--config', default=None)
    p_st.set_defaults(func=cmd_status)

    p_run = sub.add_parser('run', help='Executa o ciclo completo (Métricas + Concorrentes + Quality Score + Insights)')
    p_run.add_argument('--max-competitor-items', type=int, default=5)
    p_run.add_argument('--audit-limit', type=int, default=80)
    p_run.add_argument('--with-ollama', action='store_true', help='Usa Gemma local para sugerir hooks nas notas limítrofes')
    p_run.add_argument('--local-only', action='store_true')
    p_run.add_argument('--config', default=None)
    p_run.set_defaults(func=cmd_run_all)

    p_met = sub.add_parser('metrics', help='Coleta apenas métricas próprias (Portal, GA4, GSC, Instagram e TikTok)')
    p_met.add_argument('--local-only', action='store_true')
    p_met.add_argument('--config', default=None)
    p_met.set_defaults(func=cmd_metrics)

    p_comp = sub.add_parser('competitors', help='Executa apenas radar de concorrentes e Google Trends')
    p_comp.add_argument('--max', type=int, default=6)
    p_comp.add_argument('--local-only', action='store_true')
    p_comp.add_argument('--config', default=None)
    p_comp.set_defaults(func=cmd_competitors)

    p_aud = sub.add_parser('audit', help='Executa Quality Score & 11 Sinais de Viralidade em artigos e Reels')
    p_aud.add_argument('--limit', type=int, default=80)
    p_aud.add_argument('--with-ollama', action='store_true')
    p_aud.add_argument('--local-only', action='store_true')
    p_aud.add_argument('--config', default=None)
    p_aud.set_defaults(func=cmd_audit)

    p_add = sub.add_parser('add-competitor', help='Adiciona novo portal, canal YouTube, TikTok ou Instagram ao radar')
    p_add.add_argument('--name', required=True)
    p_add.add_argument('--platform', choices=['portal', 'youtube', 'tiktok', 'instagram'], required=True)
    p_add.add_argument('--url', required=True)
    p_add.add_argument('--category', default='inteligencia-artificial')
    p_add.add_argument('--feed-url', default='')
    p_add.add_argument('--sitemap-url', default='')
    p_add.add_argument('--config', default=None)
    p_add.set_defaults(func=cmd_add_competitor)

    p_ga = sub.add_parser('auth-google', help='Autoriza leitura do Google Analytics 4 e Search Console')
    p_ga.add_argument('--ga4-property-id', default=None)
    p_ga.add_argument('--config', default=None)
    p_ga.set_defaults(func=cmd_auth_google)

    p_q = sub.add_parser('process-queue', help='Processa oportunidades marcadas no /futuroadmin/inteligencia')
    p_q.add_argument('--max', type=int, default=3, help='Máximo de itens da fila processados por execução')
    p_q.add_argument('--dry-run', action='store_true', help='Simula sem publicar no Supabase nem nas redes')
    p_q.add_argument('--skip-social', action='store_true', help='Gera apenas os artigos no portal, sem vídeo social')
    p_q.add_argument('--local-only', action='store_true')
    p_q.add_argument('--config', default=None)
    p_q.set_defaults(func=cmd_process_queue)

    args = parser.parse_args()
    if not args.command:
        args.command = 'run'
        args.max_competitor_items = 5
        args.audit_limit = 80
        args.with_ollama = False
        args.local_only = False
        args.config = None
        return cmd_run_all(args)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
