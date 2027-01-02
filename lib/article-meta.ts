import {
  Article,
  ArticleAudioMeta,
  SocialPlatform,
  SocialPostEntry,
  SocialPostsMap,
} from './types';

export interface SocialPlatformOption {
  id: SocialPlatform;
  name: string;
  shortName: string;
  placeholder: string;
}

export const SOCIAL_PLATFORMS: SocialPlatformOption[] = [
  {
    id: 'instagram',
    name: 'Instagram',
    shortName: 'Instagram',
    placeholder: 'https://www.instagram.com/reel/...',
  },
  {
    id: 'tiktok',
    name: 'TikTok',
    shortName: 'TikTok',
    placeholder: 'https://www.tiktok.com/@umfuturoproximonews/video/...',
  },
  {
    id: 'youtube',
    name: 'YouTube',
    shortName: 'YouTube',
    placeholder: 'https://www.youtube.com/shorts/... ou https://youtu.be/...',
  },
  {
    id: 'x',
    name: 'X (Twitter)',
    shortName: 'X',
    placeholder: 'https://x.com/umfuturoproximo/status/...',
  },
  {
    id: 'linkedin',
    name: 'LinkedIn',
    shortName: 'LinkedIn',
    placeholder: 'https://www.linkedin.com/posts/...',
  },
];

const VALID_SOCIAL_PLATFORMS = new Set<SocialPlatform>([
  'instagram',
  'tiktok',
  'youtube',
  'x',
  'linkedin',
]);

export function isValidHttpUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  const trimmed = url.trim();
  if (!trimmed) return false;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

export function sanitizeSocialPosts(input: unknown): SocialPostsMap {
  if (!input || typeof input !== 'object') return {};
  const result: SocialPostsMap = {};
  for (const [rawKey, rawVal] of Object.entries(input as Record<string, unknown>)) {
    const key = rawKey.toLowerCase().trim() as SocialPlatform;
    if (!VALID_SOCIAL_PLATFORMS.has(key) || !rawVal || typeof rawVal !== 'object') continue;
    const entry = rawVal as Record<string, unknown>;
    const rawUrl = typeof entry.url === 'string' ? entry.url.trim() : '';
    const url = isValidHttpUrl(rawUrl) ? rawUrl : null;
    const rawStatus = typeof entry.status === 'string' ? entry.status.toLowerCase().trim() : '';
    const status: 'published' | 'inbox' =
      rawStatus === 'inbox' && !url ? 'inbox' : 'published';
    const publishedAt =
      typeof entry.published_at === 'string' && entry.published_at.trim()
        ? entry.published_at.trim()
        : null;

    // Só persiste se houver URL válida ou status 'inbox' explícito
    if (!url && status !== 'inbox') continue;

    const cleanEntry: SocialPostEntry = { status };
    if (url) cleanEntry.url = url;
    if (publishedAt) cleanEntry.published_at = publishedAt;
    result[key] = cleanEntry;
  }
  return result;
}

export function getPublishedSocialLinks(
  article: Pick<Article, 'social_posts'>
): Array<{ platform: SocialPlatform; name: string; shortName: string; url: string; publishedAt?: string | null }> {
  const map = sanitizeSocialPosts(article.social_posts);
  return SOCIAL_PLATFORMS.filter((p) => {
    const entry = map[p.id];
    return entry && entry.status !== 'inbox' && isValidHttpUrl(entry.url);
  }).map((p) => ({
    platform: p.id,
    name: p.name,
    shortName: p.shortName,
    url: map[p.id]!.url!,
    publishedAt: map[p.id]?.published_at || null,
  }));
}

export function getAllSocialEntries(
  article: Pick<Article, 'social_posts'>
): Array<{
  platform: SocialPlatform;
  name: string;
  shortName: string;
  url: string | null;
  status: 'published' | 'inbox';
  publishedAt?: string | null;
}> {
  const map = sanitizeSocialPosts(article.social_posts);
  return SOCIAL_PLATFORMS.filter((p) => Boolean(map[p.id])).map((p) => {
    const entry = map[p.id]!;
    return {
      platform: p.id,
      name: p.name,
      shortName: p.shortName,
      url: entry.url || null,
      status: entry.status || (entry.url ? 'published' : 'inbox'),
      publishedAt: entry.published_at || null,
    };
  });
}

export function articleHasSocialPlatform(
  article: Pick<Article, 'social_posts'>,
  platform: SocialPlatform | 'any' | 'none'
): boolean {
  const entries = getAllSocialEntries(article);
  if (platform === 'any') return entries.length > 0;
  if (platform === 'none') return entries.length === 0;
  return entries.some((e) => e.platform === platform);
}

export interface CategoryOption {
  name: string;
  slug: string;
  description: string;
}

export const PORTAL_CATEGORIES: CategoryOption[] = [
  {
    name: 'Inteligência Artificial',
    slug: 'inteligencia-artificial',
    description: 'Notícias, avanços e pesquisas sobre LLMs, modelos cognitivos e agentes autônomos',
  },
  {
    name: 'Robôs Humanoides',
    slug: 'robos-humanoides',
    description: 'Robótica corporal, humanoides bípedes e automação industrial e doméstica',
  },
  {
    name: 'Saúde & Biotec',
    slug: 'saude-biotec',
    description: 'Inovações em medicina diagnóstica, biotecnologia e IA aplicada à longevidade',
  },
  {
    name: 'Exploração Espacial',
    slug: 'exploracao-espacial',
    description: 'Lançamentos orbitais, foguetes reutilizáveis, satélites, missões espaciais e engenharia aeroespacial',
  },
  {
    name: 'Startups & Futuro',
    slug: 'startups-futuro',
    description: 'Novos investimentos, tendências emergentes e ecossistema global de tecnologia',
  },
  {
    name: 'Especial',
    slug: 'especial',
    description: 'Guias técnicos aprofundados, ensaios e dossiês especiais por Riccardo Malfer',
  },
];

const CATEGORY_NAME_MAP: Record<string, string> = Object.fromEntries(
  PORTAL_CATEGORIES.map((c) => [c.slug, c.name])
);

export function getCategoryNameBySlug(slug: string, fallbackName?: string): string {
  return CATEGORY_NAME_MAP[slug] || fallbackName || slug;
}

/**
 * Extrai o ID de vídeo de 11 caracteres de qualquer formato de URL do YouTube.
 */
export function extractYouTubeId(url: string | null | undefined): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;

  // Já é um ID puro de 11 caracteres
  if (/^[a-zA-Z0-9_-]{11}$/.test(trimmed)) {
    return trimmed;
  }

  try {
    const parsed = new URL(trimmed);
    const host = parsed.hostname.replace(/^www\./, '').toLowerCase();

    if (host === 'youtu.be') {
      const id = parsed.pathname.replace(/^\//, '').split('/')[0];
      return /^[a-zA-Z0-9_-]{11}$/.test(id) ? id : null;
    }

    if (
      host === 'youtube.com' ||
      host === 'm.youtube.com' ||
      host === 'music.youtube.com' ||
      host === 'youtube-nocookie.com'
    ) {
      const vParam = parsed.searchParams.get('v');
      if (vParam && /^[a-zA-Z0-9_-]{11}$/.test(vParam)) {
        return vParam;
      }

      const pathMatch = parsed.pathname.match(/^\/(?:embed|shorts|live|v)\/([a-zA-Z0-9_-]{11})/);
      if (pathMatch) {
        return pathMatch[1];
      }
    }
  } catch {
    // Fallback regex caso a URL venha sem protocolo
    const fallback = trimmed.match(/(?:v=|youtu\.be\/|embed\/|shorts\/)([a-zA-Z0-9_-]{11})/);
    if (fallback) return fallback[1];
  }

  return null;
}

export function getYouTubeEmbedUrl(url: string | null | undefined): string | null {
  const id = extractYouTubeId(url);
  if (!id) return null;
  return `https://www.youtube-nocookie.com/embed/${id}?rel=0&modestbranding=1`;
}

export function getYouTubeWatchUrl(url: string | null | undefined): string | null {
  const id = extractYouTubeId(url);
  if (!id) return null;
  return `https://www.youtube.com/watch?v=${id}`;
}

export function getYouTubeThumbnailUrl(url: string | null | undefined): string | null {
  const id = extractYouTubeId(url);
  if (!id) return null;
  return `https://img.youtube.com/vi/${id}/hqdefault.jpg`;
}

const UFP_CAT_REGEX = /<!--\s*ufp-cat:([a-z0-9-]+)\s*-->\s*/gi;
const UFP_YOUTUBE_REGEX = /<!--\s*ufp-youtube:([^\s]+?)\s*-->\s*/gi;
const UFP_SOCIAL_REGEX = /<!--\s*ufp-social:(\{[\s\S]*?\})\s*-->\s*/gi;
const UFP_AUDIO_REGEX = /<!--\s*ufp-audio:(\{[\s\S]*?\})\s*-->\s*/gi;

export function sanitizeAudioMeta(input: unknown): ArticleAudioMeta | null {
  if (!input || typeof input !== 'object') return null;
  const obj = input as Record<string, unknown>;
  const rawUrl = typeof obj.url === 'string' ? obj.url.trim() : '';
  if (!isValidHttpUrl(rawUrl)) return null;

  const durationSec =
    typeof obj.duration_sec === 'number' && Number.isFinite(obj.duration_sec) && obj.duration_sec > 0
      ? Math.round(obj.duration_sec)
      : null;
  const bytes =
    typeof obj.bytes === 'number' && Number.isFinite(obj.bytes) && obj.bytes > 0
      ? Math.round(obj.bytes)
      : null;
  const voice =
    typeof obj.voice === 'string' && obj.voice.trim() ? obj.voice.trim() : null;
  const generatedAt =
    typeof obj.generated_at === 'string' && obj.generated_at.trim()
      ? obj.generated_at.trim()
      : null;

  const clean: ArticleAudioMeta = { url: rawUrl };
  if (durationSec) clean.duration_sec = durationSec;
  if (bytes) clean.bytes = bytes;
  if (voice) clean.voice = voice;
  if (generatedAt) clean.generated_at = generatedAt;
  return clean;
}

export interface ParsedArticleMeta {
  cleanContent: string;
  additionalCategories: string[];
  allCategories: string[];
  youtubeUrl: string | null;
  socialPosts: SocialPostsMap;
  audioMeta: ArticleAudioMeta | null;
}

/**
 * Extrai categorias adicionais, URL de vídeo do YouTube, marcações de redes sociais e áudio narrado
 * armazenados como comentários de metadados HTML invisíveis no conteúdo do artigo.
 */
export function parseArticleMeta(
  rawContent: string,
  primaryCategorySlug?: string | null
): ParsedArticleMeta {
  const content = rawContent || '';
  const extraCats: string[] = [];
  let youtubeUrl: string | null = null;
  let socialPosts: SocialPostsMap = {};
  let audioMeta: ArticleAudioMeta | null = null;

  let match: RegExpExecArray | null;
  UFP_CAT_REGEX.lastIndex = 0;
  while ((match = UFP_CAT_REGEX.exec(content)) !== null) {
    const slug = match[1].toLowerCase().trim();
    if (slug && slug !== primaryCategorySlug && !extraCats.includes(slug)) {
      extraCats.push(slug);
    }
  }

  UFP_YOUTUBE_REGEX.lastIndex = 0;
  while ((match = UFP_YOUTUBE_REGEX.exec(content)) !== null) {
    const candidate = match[1].trim();
    if (candidate) {
      youtubeUrl = candidate;
    }
  }

  UFP_SOCIAL_REGEX.lastIndex = 0;
  while ((match = UFP_SOCIAL_REGEX.exec(content)) !== null) {
    try {
      const parsedJson = JSON.parse(match[1]);
      socialPosts = { ...socialPosts, ...sanitizeSocialPosts(parsedJson) };
    } catch {
      // Ignora JSON malformado
    }
  }

  UFP_AUDIO_REGEX.lastIndex = 0;
  while ((match = UFP_AUDIO_REGEX.exec(content)) !== null) {
    try {
      const parsedAudio = sanitizeAudioMeta(JSON.parse(match[1]));
      if (parsedAudio) audioMeta = parsedAudio;
    } catch {
      // Ignora JSON malformado
    }
  }

  const cleanContent = content
    .replace(UFP_CAT_REGEX, '')
    .replace(UFP_YOUTUBE_REGEX, '')
    .replace(UFP_SOCIAL_REGEX, '')
    .replace(UFP_AUDIO_REGEX, '')
    .trimStart();

  const allCategories: string[] = [];
  if (primaryCategorySlug) {
    allCategories.push(primaryCategorySlug);
  }
  for (const slug of extraCats) {
    if (!allCategories.includes(slug)) {
      allCategories.push(slug);
    }
  }

  return {
    cleanContent,
    additionalCategories: extraCats,
    allCategories,
    youtubeUrl,
    socialPosts,
    audioMeta,
  };
}

/**
 * Serializa categorias adicionais, URL do YouTube, links de redes sociais e áudio narrado como comentários HTML no topo do conteúdo.
 * Formato compatível com consultas PostgREST: `content.ilike.%ufp-cat:SLUG %`.
 */
export function embedArticleMeta(
  rawContent: string,
  options: {
    primaryCategorySlug: string;
    additionalCategories?: string[];
    youtubeUrl?: string | null;
    socialPosts?: SocialPostsMap | null;
    audioMeta?: ArticleAudioMeta | null;
  }
): string {
  const { cleanContent } = parseArticleMeta(rawContent, options.primaryCategorySlug);
  const metaLines: string[] = [];

  const uniqueExtras = Array.from(
    new Set(
      (options.additionalCategories || [])
        .map((s) => s.trim().toLowerCase())
        .filter((s) => s && s !== options.primaryCategorySlug && /^[a-z0-9-]+$/.test(s))
    )
  );

  for (const slug of uniqueExtras) {
    metaLines.push(`<!-- ufp-cat:${slug} -->`);
  }

  const yt = options.youtubeUrl?.trim();
  if (yt && extractYouTubeId(yt)) {
    metaLines.push(`<!-- ufp-youtube:${yt} -->`);
  }

  const cleanSocial = sanitizeSocialPosts(options.socialPosts);
  if (Object.keys(cleanSocial).length > 0) {
    const serialized = JSON.stringify(cleanSocial).replace(/-->/g, '--\\u003e');
    metaLines.push(`<!-- ufp-social:${serialized} -->`);
  }

  const cleanAudio = sanitizeAudioMeta(options.audioMeta);
  if (cleanAudio) {
    const serializedAudio = JSON.stringify(cleanAudio).replace(/-->/g, '--\\u003e');
    metaLines.push(`<!-- ufp-audio:${serializedAudio} -->`);
  }

  if (metaLines.length === 0) {
    return cleanContent;
  }

  return `${metaLines.join('\n')}\n${cleanContent}`;
}

const HOSTED_CATEGORY_COVERS: Record<string, string[]> = {
  'inteligencia-artificial': Array.from({ length: 10 }, (_, i) => `/images/covers/inteligencia-artificial-${i + 1}.webp`),
  'robos-humanoides': Array.from({ length: 8 }, (_, i) => `/images/covers/robos-humanoides-${i + 1}.webp`),
  'saude-biotec': Array.from({ length: 8 }, (_, i) => `/images/covers/saude-biotec-${i + 1}.webp`),
  'exploracao-espacial': Array.from({ length: 6 }, (_, i) => `/images/covers/exploracao-espacial-${i + 1}.webp`),
  'startups-futuro': Array.from({ length: 7 }, (_, i) => `/images/covers/startups-futuro-${i + 1}.webp`),
};

const INVALID_IMAGE_MARKERS = [
  'acrobat',
  'favicon',
  'sprite',
  'spacer',
  'pixel',
  '_16.',
  '_24.',
  '_32.',
  '-16x16',
  '-24x24',
  '-32x32',
  '/icons/',
  'overlay-base64',
  'default_article',
  'tit0.png',
];

export function getFallbackCoverUrl(categorySlug?: string | null, slug?: string | null): string {
  const list =
    (categorySlug && HOSTED_CATEGORY_COVERS[categorySlug]) ||
    HOSTED_CATEGORY_COVERS['inteligencia-artificial'];
  const key = (slug || categorySlug || 'default').trim();
  let hash = 0;
  for (let i = 0; i < key.length; i++) {
    hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  }
  return list[hash % list.length];
}

export function resolveSafeCoverUrl(
  imageUrl?: string | null,
  categorySlug?: string | null,
  slug?: string | null
): string {
  const raw = (imageUrl || '').trim();
  if (!raw) return getFallbackCoverUrl(categorySlug, slug);
  const lower = raw.toLowerCase();
  if (INVALID_IMAGE_MARKERS.some((m) => lower.includes(m))) {
    return getFallbackCoverUrl(categorySlug, slug);
  }
  return raw;
}

/**
 * Hidrata um registro bruto de Article vindo do Supabase,
 * populando `categories`, `additional_categories`, `youtube_url`, `social_posts`, `audio_url`, `audio_meta`,
 * garantindo `image_url` válida e limpando o `content`.
 */
export function hydrateArticle(article: Article): Article {
  const parsed = parseArticleMeta(article.content || '', article.category_slug);

  const nativeExtras = Array.isArray(article.additional_categories)
    ? article.additional_categories
    : [];

  const additionalCategories = Array.from(
    new Set([...nativeExtras, ...parsed.additionalCategories])
  ).filter((s) => s && s !== article.category_slug);

  const categories = Array.from(
    new Set([article.category_slug, ...additionalCategories].filter(Boolean))
  );

  const youtubeUrl = article.youtube_url || parsed.youtubeUrl || null;
  const socialPosts: SocialPostsMap = {
    ...sanitizeSocialPosts(article.social_posts),
    ...parsed.socialPosts,
  };
  const audioMeta =
    sanitizeAudioMeta(article.audio_meta) ||
    (article.audio_url ? sanitizeAudioMeta({ url: article.audio_url }) : null) ||
    parsed.audioMeta ||
    null;

  return {
    ...article,
    image_url: resolveSafeCoverUrl(article.image_url, article.category_slug, article.slug),
    content: parsed.cleanContent,
    additional_categories: additionalCategories,
    categories,
    youtube_url: youtubeUrl,
    social_posts: socialPosts,
    audio_url: audioMeta?.url || null,
    audio_meta: audioMeta,
  };
}

export function articleHasCategory(article: Article, slug: string): boolean {
  if (!slug) return false;
  if (article.category_slug === slug) return true;
  if (Array.isArray(article.categories) && article.categories.includes(slug)) return true;
  if (
    Array.isArray(article.additional_categories) &&
    article.additional_categories.includes(slug)
  ) {
    return true;
  }
  return false;
}

export function getArticleCategories(article: Article): Array<{ slug: string; name: string }> {
  const slugs =
    Array.isArray(article.categories) && article.categories.length > 0
      ? article.categories
      : [article.category_slug].filter(Boolean);

  return slugs.map((slug) => ({
    slug,
    name:
      slug === article.category_slug
        ? article.category_name || getCategoryNameBySlug(slug)
        : getCategoryNameBySlug(slug),
  }));
}
