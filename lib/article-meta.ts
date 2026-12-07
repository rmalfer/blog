import { Article } from './types';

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

export interface ParsedArticleMeta {
  cleanContent: string;
  additionalCategories: string[];
  allCategories: string[];
  youtubeUrl: string | null;
}

/**
 * Extrai categorias adicionais e URL de vídeo do YouTube armazenadas
 * como comentários de metadados HTML invisíveis no conteúdo do artigo.
 */
export function parseArticleMeta(
  rawContent: string,
  primaryCategorySlug?: string | null
): ParsedArticleMeta {
  const content = rawContent || '';
  const extraCats: string[] = [];
  let youtubeUrl: string | null = null;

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

  const cleanContent = content
    .replace(UFP_CAT_REGEX, '')
    .replace(UFP_YOUTUBE_REGEX, '')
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
  };
}

/**
 * Serializa categorias adicionais e URL do YouTube como comentários HTML no topo do conteúdo.
 * Formato compatível com consultas PostgREST: `content.ilike.%ufp-cat:SLUG %`.
 */
export function embedArticleMeta(
  rawContent: string,
  options: {
    primaryCategorySlug: string;
    additionalCategories?: string[];
    youtubeUrl?: string | null;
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

  if (metaLines.length === 0) {
    return cleanContent;
  }

  return `${metaLines.join('\n')}\n${cleanContent}`;
}

/**
 * Hidrata um registro bruto de Article vindo do Supabase,
 * populando `categories`, `additional_categories`, `youtube_url` e limpando o `content`.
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

  return {
    ...article,
    content: parsed.cleanContent,
    additional_categories: additionalCategories,
    categories,
    youtube_url: youtubeUrl,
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
