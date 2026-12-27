export type PodcastShowSlug = 'principal' | 'dossies';

export type PodcastEpisodeType = 'trailer' | 'full' | 'bonus';

export type PodcastFormatKind = 'trailer' | 'radar_roundup' | 'deep_dive';

export interface PodcastCategoryPair {
  category: string;
  subcategory?: string;
}

export interface PodcastShowConfig {
  slug: PodcastShowSlug;
  title: string;
  subtitle: string;
  description: string;
  author: string;
  owner_name: string;
  owner_email: string;
  language: string;
  copyright: string;
  cover_url: string;
  website_url: string;
  feed_url: string;
  itunes_type: 'episodic' | 'serial';
  explicit: boolean;
  categories: PodcastCategoryPair[];
  apple_podcasts_url?: string | null;
  spotify_url?: string | null;
}

export interface PodcastEpisode {
  id: string;
  guid: string;
  slug: string;
  show_slug: PodcastShowSlug;
  title: string;
  summary: string;
  show_notes_html: string;
  script_text?: string;
  audio_url: string;
  audio_bytes: number;
  duration_sec: number;
  cover_url?: string | null;
  episode_type: PodcastEpisodeType;
  format_kind: PodcastFormatKind;
  season_number?: number | null;
  episode_number?: number | null;
  article_slugs: string[];
  link_url: string;
  explicit: boolean;
  status: 'published' | 'draft';
  published_at: string;
  created_at?: string;
}

export interface PodcastHubState {
  schema_version: string;
  updated_at: string;
  r2_public_base_url: string;
  shows: Record<PodcastShowSlug, PodcastShowConfig>;
  episodes: PodcastEpisode[];
}
