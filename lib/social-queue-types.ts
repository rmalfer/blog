export type SocialSourceOrigin = 'portal' | 'muse';
export type SocialDecision = 'pending' | 'approved' | 'skipped';
export type SocialPlatformKey = 'instagram' | 'tiktok' | 'youtube' | 'x';
export type SocialPlatformStatus =
  | 'pending'
  | 'published'
  | 'scheduled'
  | 'inbox'
  | 'private'
  | 'error';

export interface SocialQueueTargets {
  instagram: boolean;
  tiktok: boolean;
  youtube: boolean;
  x: boolean;
}

export interface SocialQueueStatuses {
  instagram: SocialPlatformStatus;
  tiktok: SocialPlatformStatus;
  youtube: SocialPlatformStatus;
  x: SocialPlatformStatus;
}

export interface SocialQueueUrls {
  instagram?: string;
  tiktok?: string;
  youtube?: string;
  x?: string;
}

export interface SocialQueueItem {
  slug: string;
  title: string;
  source_origin: SocialSourceOrigin;
  category_name: string;
  category_slug: string;
  published_at: string;
  image_url: string;
  article_url: string;
  instagram_media_id?: string;
  instagram_url?: string;
  excerpt?: string;
  has_video_asset?: boolean;
  virality_score?: number | null;
  quality_score?: number | null;
  decision: SocialDecision;
  priority: number;
  targets: SocialQueueTargets;
  statuses: SocialQueueStatuses;
  urls: SocialQueueUrls;
  decided_at?: string | null;
  decided_by?: string | null;
  updated_at: string;
}

export interface SocialQueueState {
  version: number;
  updated_at: string;
  last_sync_at: string | null;
  last_instagram_scan_at: string | null;
  last_instagram_scan_error: string | null;
  items: SocialQueueItem[];
}

export function isPlatformDone(status: SocialPlatformStatus | undefined): boolean {
  return (
    status === 'published' ||
    status === 'scheduled' ||
    status === 'inbox' ||
    status === 'private'
  );
}

export function isItemAllVideosDone(item: SocialQueueItem): boolean {
  const igDone = isPlatformDone(item.statuses?.instagram);
  const ttDone = isPlatformDone(item.statuses?.tiktok);
  const ytDone = isPlatformDone(item.statuses?.youtube);
  return igDone && ttDone && ytDone;
}

export function isItemApprovedWorkDone(item: SocialQueueItem): boolean {
  if (item.decision !== 'approved') return false;
  const t = item.targets || { instagram: false, tiktok: false, youtube: false, x: false };
  const s = item.statuses || {
    instagram: 'pending',
    tiktok: 'pending',
    youtube: 'pending',
    x: 'pending',
  };
  const needsIg = t.instagram && !isPlatformDone(s.instagram);
  const needsTt = t.tiktok && !isPlatformDone(s.tiktok);
  const needsYt = t.youtube && !isPlatformDone(s.youtube);
  // Para vídeos curtos, se todos os targets de vídeo já foram publicados, considera concluído
  // (ou se era Só X, verifica se X já foi publicado)
  const hasAnyVideoTarget = t.instagram || t.tiktok || t.youtube;
  if (hasAnyVideoTarget) {
    return !needsIg && !needsTt && !needsYt;
  }
  if (t.x) {
    return isPlatformDone(s.x);
  }
  return true;
}
