import fs from 'fs';
import path from 'path';
import { supabase, supabaseAdmin } from './supabase';
import { SITE_URL } from './utils';
import {
  PodcastEpisode,
  PodcastHubState,
  PodcastShowConfig,
  PodcastShowSlug,
} from './podcast-types';

export const R2_PUBLIC_BASE_URL = (
  process.env.NEXT_PUBLIC_R2_PUBLIC_URL ||
  'https://pub-4219b2ba35ca4d578673955bfefb4d70.r2.dev'
).replace(/\/$/, '');

const PODCAST_SYNC_SOURCE = 'podcast_hub_state';
const LOCAL_PODCAST_STATE_PATH = path.join(process.cwd(), 'data', 'podcast', 'state.json');

export const DEFAULT_PODCAST_SHOWS: Record<PodcastShowSlug, PodcastShowConfig> = {
  principal: {
    slug: 'principal',
    title: 'Um Futuro Próximo',
    subtitle: 'O que hoje parece ficção, amanhã é manchete — IA, Robótica Humanoide e Deep Tech',
    description:
      'O que hoje parece ficção, amanhã é manchete. Análises técnicas, giros de notícias e dossiês aprofundados sobre Inteligência Artificial, Robôs Humanoides, Biotecnologia, Exploração Espacial e Tecnologias Emergentes, com apresentação e curadoria editorial de Riccardo Malfer. Acompanhe as reportagens completas em https://umfuturoproximo.com.br',
    author: 'Riccardo Malfer',
    owner_name: 'Riccardo Malfer',
    owner_email: 'rmalfer@gmail.com',
    language: 'pt-BR',
    copyright: `© ${new Date().getFullYear()} Um Futuro Próximo — Riccardo Malfer`,
    cover_url: `${R2_PUBLIC_BASE_URL}/podcast/covers/show-cover-3000.jpg`,
    website_url: `${SITE_URL}/podcast`,
    feed_url: `${SITE_URL}/podcast/feed.xml`,
    itunes_type: 'episodic',
    explicit: false,
    categories: [
      { category: 'Technology' },
      { category: 'News', subcategory: 'Tech News' },
      { category: 'Science' },
    ],
    apple_podcasts_url: 'https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857',
    spotify_url: 'https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI',
  },
  dossies: {
    slug: 'dossies',
    title: 'Um Futuro Próximo: Dossiês & Engenharia',
    subtitle: 'Guias técnicos de arquitetura de IA, LLMs locais e robótica humanoide',
    description:
      'Episódios especiais de mergulho técnico em arquitetura de Inteligência Artificial em produção, LLMs locais, protocolos de agentes, sensores e engenharia de robôs humanoides. Apresentado por Riccardo Malfer.',
    author: 'Riccardo Malfer',
    owner_name: 'Riccardo Malfer',
    owner_email: 'rmalfer@gmail.com',
    language: 'pt-BR',
    copyright: `© ${new Date().getFullYear()} Um Futuro Próximo — Riccardo Malfer`,
    cover_url: `${R2_PUBLIC_BASE_URL}/podcast/covers/show-deepdive-3000.jpg`,
    website_url: `${SITE_URL}/podcast`,
    feed_url: `${SITE_URL}/podcast/dossies/feed.xml`,
    itunes_type: 'episodic',
    explicit: false,
    categories: [
      { category: 'Technology' },
      { category: 'Science' },
    ],
    apple_podcasts_url: 'https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857',
    spotify_url: 'https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI',
  },
};

function readLocalPodcastState(): PodcastHubState | null {
  try {
    if (process.env.VERCEL !== '1' && fs.existsSync(LOCAL_PODCAST_STATE_PATH)) {
      const raw = fs.readFileSync(LOCAL_PODCAST_STATE_PATH, 'utf8');
      return JSON.parse(raw) as PodcastHubState;
    }
  } catch (err) {
    console.warn('readLocalPodcastState warning:', err);
  }
  return null;
}

export async function getPodcastHubState(): Promise<PodcastHubState> {
  let cloudState: PodcastHubState | null = null;

  try {
    const client = supabaseAdmin || supabase;
    const { data, error } = await client
      .from('sync_logs')
      .select('details, started_at')
      .eq('source', PODCAST_SYNC_SOURCE)
      .order('started_at', { ascending: false })
      .limit(1);

    if (!error && data && data.length > 0 && data[0].details) {
      cloudState = data[0].details as PodcastHubState;
    }
  } catch (err) {
    console.warn('getPodcastHubState Supabase warning:', err);
  }

  const localState = readLocalPodcastState();

  // Escolhe o estado mais recente entre Cloud Bridge e arquivo local (em dev)
  let chosen = cloudState;
  if (localState && (!chosen || (localState.updated_at || '') > (chosen.updated_at || ''))) {
    chosen = localState;
  }

  const mergedShows: Record<PodcastShowSlug, PodcastShowConfig> = {
    principal: {
      ...DEFAULT_PODCAST_SHOWS.principal,
      ...(chosen?.shows?.principal || {}),
    },
    dossies: {
      ...DEFAULT_PODCAST_SHOWS.dossies,
      ...(chosen?.shows?.dossies || {}),
    },
  };

  const episodes = Array.isArray(chosen?.episodes)
    ? [...chosen!.episodes].sort(
        (a, b) => new Date(b.published_at).getTime() - new Date(a.published_at).getTime()
      )
    : [];

  return {
    schema_version: chosen?.schema_version || '1.0',
    updated_at: chosen?.updated_at || new Date().toISOString(),
    r2_public_base_url: chosen?.r2_public_base_url || R2_PUBLIC_BASE_URL,
    shows: mergedShows,
    episodes,
  };
}

export async function getPublishedPodcastEpisodes(
  showSlug: PodcastShowSlug = 'principal'
): Promise<{ show: PodcastShowConfig; episodes: PodcastEpisode[] }> {
  const state = await getPodcastHubState();
  const show = state.shows[showSlug] || DEFAULT_PODCAST_SHOWS.principal;
  const episodes = state.episodes.filter((ep) => {
    if (ep.status !== 'published' || !ep.audio_url) return false;
    if (showSlug === 'principal') {
      // O feed principal concentra todos os episódios da marca (ou os marcados para 'principal')
      return ep.show_slug === 'principal' || !ep.show_slug;
    }
    return ep.show_slug === showSlug;
  });
  return { show, episodes };
}
