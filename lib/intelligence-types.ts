export type CompetitorPlatform = 'portal' | 'youtube' | 'tiktok' | 'instagram';

export interface IntelligenceCompetitor {
  id: string;
  name: string;
  platform: CompetitorPlatform;
  category_slug: string;
  handle_or_url: string;
  feed_url?: string | null;
  sitemap_url?: string | null;
  followers_count?: number;
  weight_editorial?: number;
  is_active: boolean;
  last_checked_at?: string | null;
}

export interface IntelligenceCompetitorItem {
  competitor_id: string;
  competitor_name: string;
  platform: CompetitorPlatform;
  url: string;
  title: string;
  content_type: 'article' | 'video' | 'short' | 'reel' | 'tiktok' | 'carousel';
  category_slug: string;
  published_at?: string | null;
  duration_seconds?: number | null;
  views_count: number;
  likes_count: number;
  comments_count: number;
  shares_count?: number;
  engagement_rate: number;
  benchmark_percentile: number;
  keywords: string[];
  thumbnail_url?: string | null;
  excerpt?: string | null;
}

export interface ViralitySignalScore {
  id: string;
  label: string;
  score: number; // 0 to 10 (Buzzfy-inspired 11 signals)
  note: string;
}

export interface AuditFinding {
  criterion: string;
  score: number;
  severity: 'low' | 'medium' | 'high' | 'blocker';
  evidence: string;
  recommendation: string;
}

export interface IntelligenceQualityAudit {
  article_id?: string | null;
  article_status?: string;
  slug: string;
  title: string;
  category_slug?: string;
  content_type: 'article' | 'reel' | 'carousel' | 'tiktok';
  version_hash: string;
  quality_score: number;
  virality_score: number;
  seo_score: number;
  readability_score: number;
  editorial_score: number;
  audio_video_score: number;
  gate_status: 'excellent' | 'approvable' | 'needs_review' | 'blocked';
  hard_blocks: string[];
  virality_signals: ViralitySignalScore[];
  findings: AuditFinding[];
  recommendations: string[];
  technical_metrics: Record<string, any>;
  human_approval_status: 'pending' | 'approved' | 'revision_requested';
  approved_by?: string | null;
  approved_at?: string | null;
  audited_at: string;
}

export interface OwnSocialPostMetric {
  id: string;
  platform: 'instagram' | 'tiktok' | 'youtube' | 'x';
  source_origin?: 'portal_local' | 'externo_muse';
  slug?: string | null;
  title: string;
  permalink: string;
  media_type: string;
  published_at?: string | null;
  duration_seconds?: number | null;
  views_count: number;
  reach_count: number;
  likes_count: number;
  comments_count: number;
  shares_count: number;
  saves_count: number;
  avg_watch_time_sec: number;
  watch_through_pct: number;
  rewatch_ratio: number;
  shares_to_reach_pct: number;
  saves_to_reach_pct: number;
  engagement_rate_pct: number;
  insights_available: boolean;
  repurpose_suggestion?: string | null;
}

export interface OwnPortalArticleMetric {
  id: string;
  slug: string;
  title: string;
  category_name: string;
  category_slug: string;
  status: string;
  is_original: boolean;
  word_count: number;
  published_at: string;
  views_count: number;
  avg_engagement_sec?: number;
  gsc_clicks?: number;
  gsc_impressions?: number;
  gsc_ctr?: number;
  gsc_position?: number;
  has_instagram: boolean;
  has_tiktok: boolean;
  has_youtube: boolean;
  has_x?: boolean;
}

export interface IntelligenceTrendOpportunity {
  id: string;
  topic: string;
  category_slug: string;
  source_type: 'google_trends' | 'competitor_cluster' | 'content_gap';
  heat_score: number;
  competitor_mentions: number;
  already_covered: boolean;
  matching_article_slug?: string | null;
  suggested_angle: string;
  suggested_formats: string[];
  evidence: Array<{ source: string; title: string; url?: string; views?: number }>;
  detected_at: string;
}

export interface StrategicRecommendation {
  id: string;
  category: 'growth' | 'repurpose' | 'seo' | 'content_gap' | 'timing' | 'quality';
  priority: 'high' | 'medium' | 'low';
  title: string;
  why: string;
  action: string;
  metric_badge?: string;
  related_slug?: string | null;
}

export interface ProductionQueueItem {
  id: string;
  source_kind: 'trend_gap' | 'competitor_item' | 'recommendation' | 'quality_optimize';
  topic: string;
  category_slug: string;
  suggested_angle: string;
  evidence: Array<{ source: string; title: string; url?: string; views?: number }>;
  findings?: AuditFinding[];
  heat_score?: number;
  related_slug?: string | null;
  target_article: boolean;
  target_social: boolean;
  publish_mode: 'published' | 'draft';
  status: 'queued' | 'processing' | 'done' | 'error';
  queued_at: string;
  queued_by?: string | null;
  processed_at?: string | null;
  result_slug?: string | null;
  result_article_url?: string | null;
  error_message?: string | null;
}

export interface IntelligenceHubState {
  schema_version: string;
  updated_at: string;
  DedicatedTablesReady?: boolean;
  integration_health: Record<
    string,
    {
      status: 'connected' | 'partial' | 'not_configured' | 'error';
      label: string;
      detail: string;
      setup_hint?: string;
    }
  >;
  own_metrics: {
    summary: Record<string, any>;
    portal_articles: OwnPortalArticleMetric[];
    social_posts: OwnSocialPostMetric[];
    search_console_queries: Array<{
      query: string;
      clicks: number;
      impressions: number;
      ctr: number;
      position: number;
    }>;
    timing_heatmap: Array<{
      day: string;
      slot: string;
      score: number;
      posts_count: number;
    }>;
    last_collected_at: string | null;
  };
  competitors: IntelligenceCompetitor[];
  competitor_items: IntelligenceCompetitorItem[];
  benchmark_summary: Record<string, any>;
  trends: IntelligenceTrendOpportunity[];
  quality_audits: IntelligenceQualityAudit[];
  recommendations: StrategicRecommendation[];
  production_queue?: ProductionQueueItem[];
}
