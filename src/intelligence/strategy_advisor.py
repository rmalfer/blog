"""
Motor Estrategista & Aprendizado Local (Zero-Token).

Cruza métricas próprias, concorrentes, Content Gaps e auditorias de qualidade para gerar
recomendações priorizadas e acionáveis no painel `/futuroadmin`.
"""

from typing import Any, Dict, List


def build_strategic_recommendations(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    recs: List[Dict[str, Any]] = []
    own = state.get('own_metrics') or {}
    summary = own.get('summary') or {}
    portal_articles = own.get('portal_articles') or []
    social_posts = own.get('social_posts') or []
    trends = state.get('trends') or []
    audits = state.get('quality_audits') or []
    health = state.get('integration_health') or {}
    bench = state.get('benchmark_summary') or {}

    # 1. Content Gaps Urgentes dos Concorrentes
    gaps = [t for t in trends if not t.get('already_covered')]
    for g in gaps[:3]:
        recs.append({
            'id': f"rec-gap-{g['id']}",
            'category': 'content_gap',
            'priority': 'high',
            'title': f"Oportunidade de Pauta Quente: {g['topic']}",
            'why': f"Detectado com calor {g['heat_score']}/100 ({g['competitor_mentions']} menções em concorrentes/trends) e ainda sem cobertura no portal.",
            'action': g.get('suggested_angle') or f"Produzir artigo analítico + Reel de 25s sobre {g['topic']}.",
            'metric_badge': f"Heat {g['heat_score']}",
            'related_slug': None,
        })

    # 2. Matérias excelentes no portal que ainda não viraram Reel/TikTok
    audit_by_slug = {a['slug']: a for a in audits if a.get('content_type') == 'article'}
    unposted_gems = [
        a for a in portal_articles
        if a.get('status') == 'published'
        and not a.get('has_instagram')
        and not a.get('has_tiktok')
        and (audit_by_slug.get(a['slug'], {}).get('quality_score', 0) >= 82)
    ]
    if unposted_gems:
        top_gem = sorted(unposted_gems, key=lambda x: audit_by_slug.get(x['slug'], {}).get('virality_score', 0), reverse=True)[0]
        v_score = audit_by_slug.get(top_gem['slug'], {}).get('virality_score', 85)
        recs.append({
            'id': f"rec-repurpose-{top_gem['slug'][:24]}",
            'category': 'repurpose',
            'priority': 'high',
            'title': f"Transformar em Reel 9:16 + TikTok: \"{top_gem['title'][:68]}\"",
            'why': f"Esta matéria já está publicada com alto score editorial/viral ({v_score}/100), mas ainda não foi distribuída em @umfuturoproximonews.",
            'action': f"Execute: python main_social.py run --slug {top_gem['slug']}",
            'metric_badge': f"{len(unposted_gems)} prontas p/ vídeo",
            'related_slug': top_gem['slug'],
        })

    # 2B. Comparativo de Origem: Fábrica Local vs. Externo (Meta Muse / Avulsos)
    origin_cmp = summary.get('origin_comparison') or {}
    loc_o = origin_cmp.get('portal_local') or {}
    ext_o = origin_cmp.get('externo_muse') or {}
    if ext_o.get('posts', 0) > 0 and loc_o.get('posts', 0) > 0:
        winner = 'Externo / Meta Muse' if ext_o.get('avg_views', 0) > loc_o.get('avg_views', 0) else 'Fábrica Local'
        recs.append({
            'id': 'rec-origin-comparison',
            'category': 'growth',
            'priority': 'medium',
            'title': f"Comparativo de Produção: {winner} lidera em média de views",
            'why': (
                f"Fábrica Local: {loc_o.get('posts', 0)} posts ({loc_o.get('avg_views', 0)} views/post) vs. "
                f"Externo / Muse: {ext_o.get('posts', 0)} posts ({ext_o.get('avg_views', 0)} views/post)."
            ),
            'action': 'Acompanhe na aba Métricas & Redes Sociais quais ganchos do Muse e da Fábrica Local retêm mais e replique o padrão vencedor.',
            'metric_badge': f"Local {loc_o.get('avg_views', 0)} vs Muse {ext_o.get('avg_views', 0)}",
            'related_slug': None,
        })

    # 2C. Diagnóstico 48h de Retenção nos YouTube Shorts
    yt_shorts = [p for p in social_posts if p.get('platform') == 'youtube' and p.get('media_type') == 'YOUTUBE_SHORT']
    yt_shorts_ret = [p for p in yt_shorts if (p.get('watch_through_pct') or 0) > 0]
    if yt_shorts_ret:
        avg_ret = round(sum(p['watch_through_pct'] for p in yt_shorts_ret) / len(yt_shorts_ret), 1)
        best_yt = max(yt_shorts_ret, key=lambda x: x['watch_through_pct'])
        recs.append({
            'id': 'rec-yt-shorts-retention',
            'category': 'growth',
            'priority': 'high' if avg_ret < 75 else 'medium',
            'title': f"Retenção média dos YouTube Shorts: {avg_ret}% (líder: {best_yt['watch_through_pct']}%)",
            'why': f"O Short \"{best_yt['title'][:58]}\" atingiu {best_yt['watch_through_pct']}% de duração média vista. Meta recomendada para escalar no feed: ≥75% de permanência e ~100% visto.",
            'action': 'Compare o Frame 0 e a curva de 48h dos Shorts acima de 80% contra os abaixo de 65% e mantenha o CTA de comentário de 1 palavra no final.',
            'metric_badge': f"Retenção {avg_ret}%",
            'related_slug': best_yt.get('slug'),
        })

    # 3. Escopos de API para métricas profundas (Instagram Insights / GA4 / TikTok Display)
    ig_h = health.get('instagram') or {}
    if ig_h.get('status') == 'partial':
        recs.append({
            'id': 'rec-ig-insights-scope',
            'category': 'growth',
            'priority': 'medium',
            'title': 'Desbloquear Retenção, Alcance e Salvamentos na API do Instagram',
            'why': 'O token atual já lê seus posts, curtidas e comentários, mas não possui o escopo gratuito instagram_business_manage_insights.',
            'action': 'Ao renovar o token no painel Meta Developers, marque instagram_business_manage_insights para liberar Shares-to-Reach, Saves-to-Reach e Watch-Through %.',
            'metric_badge': 'API Gratuita',
            'related_slug': None,
        })

    ga4_h = health.get('ga4') or {}
    if ga4_h.get('status') == 'not_configured':
        recs.append({
            'id': 'rec-connect-ga4-gsc',
            'category': 'seo',
            'priority': 'medium',
            'title': 'Conectar GA4 + Google Search Console (100% Gratuito / Zero Tokens)',
            'why': 'O portal já coleta dados com a tag G-KX51DSGRWD; conectar a API local trará pageviews reais por matéria, CTR no Google e queries em ascensão.',
            'action': 'Execute uma única vez: python main_intelligence.py auth-google --ga4-property-id SEU_PROPERTY_ID',
            'metric_badge': 'GA4 + GSC',
            'related_slug': None,
        })

    # 4. Benchmark de Formato & Duração contra Concorrentes
    dur_stats = bench.get('avg_views_by_duration') or {}
    if any(dur_stats.values()):
        best_bucket = max(dur_stats.items(), key=lambda kv: kv[1])
        bucket_labels = {
            'curto_ate_35s': 'Vídeos curtos (até 35s)',
            'medio_36_90s': 'Vídeos médios (36s a 90s)',
            'longo_90s_mais': 'Vídeos analíticos (>90s)',
        }
        recs.append({
            'id': 'rec-benchmark-duration',
            'category': 'growth',
            'priority': 'medium',
            'title': f"Padrão Vencedor nos Concorrentes: {bucket_labels.get(best_bucket[0], best_bucket[0])}",
            'why': f"Nos canais monitorados de IA e Robótica, essa faixa de duração lidera com média de {best_bucket[1]:,} visualizações.".replace(',', '.'),
            'action': 'Priorize essa janela de tempo e abra com dado concreto nos primeiros 2,5 segundos.',
            'metric_badge': f"~{best_bucket[1]:,} views".replace(',', '.'),
            'related_slug': None,
        })

    # 5. Qualidade Editorial & Prontidão Google AdSense (foco nos artigos PUBLICADOS)
    adsense_ready = int(summary.get('portal_adsense_ready_800w') or 0)
    published_audits = [
        a for a in audits
        if a.get('content_type') == 'article' and a.get('article_status') == 'published'
    ]
    blocked_pub = [a for a in published_audits if a.get('gate_status') in ('blocked', 'needs_review')]
    blocked_all = [a for a in audits if a.get('gate_status') in ('blocked', 'needs_review')]
    target_blocked = blocked_pub if blocked_pub else blocked_all
    if target_blocked:
        worst = sorted(target_blocked, key=lambda x: x.get('quality_score', 100))[0]
        scope_label = (
            f"{len(blocked_pub)} artigos publicados"
            if blocked_pub
            else f"{len(blocked_all)} peças (rascunhos/reels)"
        )
        recs.append({
            'id': 'rec-quality-cleanup',
            'category': 'quality',
            'priority': 'high' if blocked_pub else 'medium',
            'title': f"AdSense Quality Gate: {scope_label} abaixo de 80 (ex.: \"{worst['title'][:46]}...\")",
            'why': f"Score atual {worst['quality_score']}/100 ({', '.join(worst.get('hard_blocks') or [f.get('criterion', 'SEO/clichês') for f in (worst.get('findings') or [])[:2]] or ['otimização de estrutura/SEO'])}).",
            'action': 'Abra a aba Quality Gate e clique em "Otimizar p/ AdSense" para melhorar via Ollama no próximo run_daily.',
            'metric_badge': f"{adsense_ready} autorais 800w+",
            'related_slug': worst.get('slug'),
        })

    # 5B. Equilíbrio de categorias publicadas para revisão manual do AdSense
    pub_articles_only = [a for a in portal_articles if a.get('status') == 'published']
    if pub_articles_only:
        cat_counts: Dict[str, int] = {}
        for a in pub_articles_only:
            c = a.get('category_slug') or ''
            if c:
                cat_counts[c] = cat_counts.get(c, 0) + 1
        thin_cats = [(c, n) for c, n in cat_counts.items() if n < 5]
        if thin_cats:
            thin_cats.sort(key=lambda x: x[1])
            c_slug, c_num = thin_cats[0]
            recs.append({
                'id': f"rec-adsense-cat-{c_slug}",
                'category': 'seo',
                'priority': 'medium',
                'title': f"Equilíbrio AdSense: editoria '{c_slug}' tem apenas {c_num} artigos publicados",
                'why': 'Revisores do Google AdSense navegam por todas as abas do menu principal; categorias com menos de 5–6 artigos aparentam acervo raso.',
                'action': f"Publique mais {max(1, 6 - c_num)} artigos aprofundados (800+ palavras) em '{c_slug}' antes da revisão.",
                'metric_badge': f"{c_num}/6 artigos",
                'related_slug': None,
            })

    # 6. Melhor Janela de Publicação
    heatmap = own.get('timing_heatmap') or []
    active_slots = [h for h in heatmap if h.get('posts_count', 0) > 0]
    if active_slots:
        best_slot = max(active_slots, key=lambda h: h.get('score', 0))
        recs.append({
            'id': 'rec-best-timing',
            'category': 'timing',
            'priority': 'low',
            'title': f"Melhor Janela Histórica: {best_slot['day']} • {best_slot['slot']}",
            'why': f"Concentra o maior índice relativo de performance ({best_slot['score']}/100) entre suas publicações.",
            'action': 'Agende os principais Reels e artigos de destaque nesta faixa horária.',
            'metric_badge': f"Score {best_slot['score']}",
            'related_slug': None,
        })

    return recs
