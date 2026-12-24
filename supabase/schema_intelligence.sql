-- ==============================================================================
-- CAMADA ADITIVA: AI CONTENT INTELLIGENCE & BENCHMARK ('UM FUTURO PRÓXIMO')
-- Autor: Riccardo Malfer
-- IMPORTANTE: Script 100% ADITIVO (CREATE TABLE IF NOT EXISTS).
-- Não apaga, não altera e não interfere nas tabelas existentes (articles, categories, sync_logs).
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ------------------------------------------------------------------------------
-- 1. Concorrentes e Perfis de Referência Monitorados
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intelligence_competitors (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('portal', 'youtube', 'tiktok', 'instagram')),
    category_slug TEXT NOT NULL DEFAULT 'inteligencia-artificial',
    handle_or_url TEXT NOT NULL UNIQUE,
    feed_url TEXT,
    sitemap_url TEXT,
    followers_count BIGINT DEFAULT 0,
    weight_editorial NUMERIC(5,2) DEFAULT 1.00,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_checked_at TIMESTAMPTZ,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intel_comp_cat_plat
    ON public.intelligence_competitors(category_slug, platform)
    WHERE is_active = TRUE;

-- ------------------------------------------------------------------------------
-- 2. Publicações Coletadas dos Concorrentes (Artigos, Vídeos, Shorts, Reels, TikToks)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intelligence_competitor_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    competitor_id UUID NOT NULL REFERENCES public.intelligence_competitors(id) ON DELETE CASCADE,
    external_id TEXT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content_type TEXT NOT NULL DEFAULT 'article' CHECK (content_type IN ('article', 'video', 'short', 'reel', 'tiktok', 'carousel')),
    category_slug TEXT NOT NULL DEFAULT 'inteligencia-artificial',
    published_at TIMESTAMPTZ,
    duration_seconds INTEGER,
    views_count BIGINT DEFAULT 0,
    likes_count BIGINT DEFAULT 0,
    comments_count BIGINT DEFAULT 0,
    shares_count BIGINT DEFAULT 0,
    engagement_rate NUMERIC(8,4) DEFAULT 0,
    benchmark_percentile NUMERIC(5,2) DEFAULT 0,
    keywords TEXT[] DEFAULT '{}',
    thumbnail_url TEXT,
    excerpt TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intel_comp_items_comp_id
    ON public.intelligence_competitor_items(competitor_id);
CREATE INDEX IF NOT EXISTS idx_intel_comp_items_pub
    ON public.intelligence_competitor_items(category_slug, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_intel_comp_items_views
    ON public.intelligence_competitor_items(views_count DESC);

-- ------------------------------------------------------------------------------
-- 3. Snapshots Temporais de Métricas Próprias (Portal GA4, Search Console, IG, TikTok, YouTube)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intelligence_metrics_snapshots (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    article_id UUID REFERENCES public.articles(id) ON DELETE CASCADE,
    slug TEXT,
    platform TEXT NOT NULL CHECK (platform IN ('portal_ga4', 'google_gsc', 'portal_internal', 'instagram', 'tiktok', 'youtube')),
    external_post_id TEXT,
    post_url TEXT,
    title TEXT,
    window_label TEXT NOT NULL DEFAULT 'latest' CHECK (window_label IN ('1h', '6h', '24h', '48h', '7d', '30d', 'latest')),
    views_count BIGINT DEFAULT 0,
    reach_count BIGINT DEFAULT 0,
    likes_count BIGINT DEFAULT 0,
    comments_count BIGINT DEFAULT 0,
    shares_count BIGINT DEFAULT 0,
    saves_count BIGINT DEFAULT 0,
    avg_watch_time_sec NUMERIC(8,2) DEFAULT 0,
    watch_through_pct NUMERIC(6,2) DEFAULT 0,
    rewatch_ratio NUMERIC(6,3) DEFAULT 0,
    shares_to_reach_pct NUMERIC(6,3) DEFAULT 0,
    saves_to_reach_pct NUMERIC(6,3) DEFAULT 0,
    engagement_rate_pct NUMERIC(6,3) DEFAULT 0,
    gsc_clicks BIGINT DEFAULT 0,
    gsc_impressions BIGINT DEFAULT 0,
    gsc_ctr NUMERIC(6,3) DEFAULT 0,
    gsc_position NUMERIC(6,2) DEFAULT 0,
    raw_metrics JSONB DEFAULT '{}'::jsonb,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intel_metrics_article_id
    ON public.intelligence_metrics_snapshots(article_id);
CREATE INDEX IF NOT EXISTS idx_intel_metrics_plat_time
    ON public.intelligence_metrics_snapshots(platform, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_intel_metrics_slug
    ON public.intelligence_metrics_snapshots(slug, platform);

-- ------------------------------------------------------------------------------
-- 4. Auditorias de Qualidade & Pontuação Viral (Zero-Token + Diagnóstico Editorial)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intelligence_quality_audits (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    article_id UUID REFERENCES public.articles(id) ON DELETE CASCADE,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    content_type TEXT NOT NULL DEFAULT 'article' CHECK (content_type IN ('article', 'reel', 'carousel', 'tiktok')),
    version_hash TEXT NOT NULL,
    quality_score NUMERIC(5,2) NOT NULL DEFAULT 0,
    virality_score NUMERIC(5,2) NOT NULL DEFAULT 0,
    seo_score NUMERIC(5,2) DEFAULT 0,
    readability_score NUMERIC(5,2) DEFAULT 0,
    editorial_score NUMERIC(5,2) DEFAULT 0,
    audio_video_score NUMERIC(5,2) DEFAULT 0,
    gate_status TEXT NOT NULL DEFAULT 'approvable' CHECK (gate_status IN ('excellent', 'approvable', 'needs_review', 'blocked')),
    hard_blocks TEXT[] DEFAULT '{}',
    virality_signals JSONB DEFAULT '[]'::jsonb,
    findings JSONB DEFAULT '[]'::jsonb,
    recommendations JSONB DEFAULT '[]'::jsonb,
    technical_metrics JSONB DEFAULT '{}'::jsonb,
    human_approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (human_approval_status IN ('pending', 'approved', 'revision_requested')),
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    audited_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (slug, content_type, version_hash)
);

CREATE INDEX IF NOT EXISTS idx_intel_audits_article_id
    ON public.intelligence_quality_audits(article_id);
CREATE INDEX IF NOT EXISTS idx_intel_audits_slug_type
    ON public.intelligence_quality_audits(slug, content_type, audited_at DESC);
CREATE INDEX IF NOT EXISTS idx_intel_audits_gate
    ON public.intelligence_quality_audits(gate_status, quality_score DESC);

-- ------------------------------------------------------------------------------
-- 5. Radar de Tendências & Content Gaps (Oportunidades de Pauta)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intelligence_trends (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    topic TEXT NOT NULL,
    category_slug TEXT NOT NULL DEFAULT 'inteligencia-artificial',
    source_type TEXT NOT NULL DEFAULT 'competitor_cluster' CHECK (source_type IN ('google_trends', 'competitor_cluster', 'content_gap')),
    heat_score NUMERIC(5,2) NOT NULL DEFAULT 50,
    competitor_mentions INTEGER DEFAULT 1,
    already_covered BOOLEAN DEFAULT FALSE,
    matching_article_slug TEXT,
    suggested_angle TEXT,
    suggested_formats TEXT[] DEFAULT '{"article","reel"}',
    evidence JSONB DEFAULT '[]'::jsonb,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intel_trends_heat
    ON public.intelligence_trends(category_slug, heat_score DESC, detected_at DESC);

-- ------------------------------------------------------------------------------
-- 6. Segurança (RLS + Grants para Data API seguindo padrão do projeto)
-- Nota: Nenhum token/credencial é armazenado nestas tabelas (segredos ficam locais em data/).
-- Quando SUPABASE_SERVICE_ROLE_KEY estiver configurado na Vercel e no settings.yaml,
-- você pode restringir as policies abaixo adicionando `TO service_role`.
-- ------------------------------------------------------------------------------
ALTER TABLE public.intelligence_competitors ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.intelligence_competitor_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.intelligence_metrics_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.intelligence_quality_audits ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.intelligence_trends ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.intelligence_competitors TO anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.intelligence_competitor_items TO anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.intelligence_metrics_snapshots TO anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.intelligence_quality_audits TO anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.intelligence_trends TO anon, authenticated, service_role;

DROP POLICY IF EXISTS "Admin API access on intelligence_competitors" ON public.intelligence_competitors;
CREATE POLICY "Admin API access on intelligence_competitors"
    ON public.intelligence_competitors FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Admin API access on intelligence_competitor_items" ON public.intelligence_competitor_items;
CREATE POLICY "Admin API access on intelligence_competitor_items"
    ON public.intelligence_competitor_items FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Admin API access on intelligence_metrics_snapshots" ON public.intelligence_metrics_snapshots;
CREATE POLICY "Admin API access on intelligence_metrics_snapshots"
    ON public.intelligence_metrics_snapshots FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Admin API access on intelligence_quality_audits" ON public.intelligence_quality_audits;
CREATE POLICY "Admin API access on intelligence_quality_audits"
    ON public.intelligence_quality_audits FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Admin API access on intelligence_trends" ON public.intelligence_trends;
CREATE POLICY "Admin API access on intelligence_trends"
    ON public.intelligence_trends FOR ALL USING (true) WITH CHECK (true);

-- Trigger de updated_at para concorrentes
DROP TRIGGER IF EXISTS trg_intel_competitors_updated_at ON public.intelligence_competitors;
CREATE TRIGGER trg_intel_competitors_updated_at
    BEFORE UPDATE ON public.intelligence_competitors
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
