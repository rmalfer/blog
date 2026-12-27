-- ==============================================================================
-- CAMADA ADITIVA: PODCAST & NARRAÇÃO DE ARTIGOS ('UM FUTURO PRÓXIMO')
-- Autor: Riccardo Malfer
-- IMPORTANTE: Script 100% ADITIVO (CREATE TABLE IF NOT EXISTS).
-- O portal já opera imediatamente via Cloud Bridge (sync_logs source='podcast_hub_state')
-- e metadados ufp-audio em public.articles. Este SQL cria a tabela relacional opcional.
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS public.podcast_episodes (
    id TEXT PRIMARY KEY,
    guid TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    show_slug TEXT NOT NULL DEFAULT 'principal' CHECK (show_slug IN ('principal', 'dossies')),
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    show_notes_html TEXT NOT NULL,
    script_text TEXT,
    audio_url TEXT NOT NULL,
    audio_bytes BIGINT NOT NULL CHECK (audio_bytes > 0),
    duration_sec INTEGER NOT NULL CHECK (duration_sec > 0),
    cover_url TEXT,
    episode_type TEXT NOT NULL DEFAULT 'full' CHECK (episode_type IN ('trailer', 'full', 'bonus')),
    format_kind TEXT NOT NULL DEFAULT 'radar_roundup' CHECK (format_kind IN ('trailer', 'radar_roundup', 'deep_dive')),
    season_number INTEGER DEFAULT 1,
    episode_number INTEGER,
    article_slugs TEXT[] DEFAULT '{}',
    link_url TEXT,
    explicit BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'draft')),
    published_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_podcast_episodes_show_pub
    ON public.podcast_episodes(show_slug, status, published_at DESC);

ALTER TABLE public.podcast_episodes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public Read Published Podcast Episodes" ON public.podcast_episodes;
CREATE POLICY "Public Read Published Podcast Episodes"
    ON public.podcast_episodes
    FOR SELECT
    TO anon, authenticated
    USING (status = 'published');

DROP POLICY IF EXISTS "Service Role Full Access Podcast Episodes" ON public.podcast_episodes;
CREATE POLICY "Service Role Full Access Podcast Episodes"
    ON public.podcast_episodes
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.podcast_episodes TO anon, authenticated;
GRANT ALL ON public.podcast_episodes TO service_role;

DROP TRIGGER IF EXISTS trg_podcast_episodes_updated_at ON public.podcast_episodes;
CREATE TRIGGER trg_podcast_episodes_updated_at
    BEFORE UPDATE ON public.podcast_episodes
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
