import React from 'react';
import { notFound } from 'next/navigation';
import { Metadata } from 'next';
import Link from 'next/link';
import {
  getArticleBySlug,
  getRelatedArticles,
  getTrendingArticles,
  getPublishedArticles,
} from '@/lib/supabase';
import { formatDate, SITE_URL } from '@/lib/utils';
import {
  formatLeadSubtitle,
  generateSeoTitle,
  generateImageAlt,
  extractArticleHighlights,
  getHighlightsHeading,
  enrichArticleContentWithInternalLinks,
  stripHtml,
} from '@/lib/seo';
import { ShareButtons } from '@/components/ShareButtons';
import { SocialPostBadges } from '@/components/SocialPostBadges';
import { ArticleAudioPlayer } from '@/components/ArticleAudioPlayer';
import { AdSenseSlot } from '@/components/AdSenseSlot';
import { Sidebar } from '@/components/Sidebar';
import { ArticleCard } from '@/components/ArticleCard';
import { YouTubeEmbed } from '@/components/YouTubeEmbed';
import { SafeCoverImage } from '@/components/SafeCoverImage';
import {
  getArticleCategories,
  getFallbackCoverUrl,
  getYouTubeEmbedUrl,
  getYouTubeThumbnailUrl,
  getYouTubeWatchUrl,
} from '@/lib/article-meta';
import { getAdminSession } from '@/lib/admin-auth';
import { Clock, ExternalLink, Sparkles, ChevronRight, Play, Eye } from 'lucide-react';

interface ArticlePageProps {
  params: Promise<{ slug: string }>;
  searchParams?: Promise<{ preview?: string }>;
}

const siteUrl = SITE_URL;

function toValidIso8601(dateStr?: string | null): string {
  if (!dateStr) return new Date().toISOString();
  try {
    const d = new Date(dateStr);
    return isNaN(d.getTime()) ? new Date().toISOString() : d.toISOString();
  } catch {
    return new Date().toISOString();
  }
}

export async function generateMetadata({ params, searchParams }: ArticlePageProps): Promise<Metadata> {
  const { slug } = await params;
  const resolvedSearch = searchParams ? await searchParams : {};
  const wantsPreview = resolvedSearch?.preview === '1';
  const isAdmin = wantsPreview ? Boolean(await getAdminSession()) : false;
  const article = await getArticleBySlug(slug, { includeInactive: isAdmin });

  if (!article || (article.status !== 'published' && !isAdmin)) {
    return {
      title: 'Notícia indisponível',
      robots: {
        index: false,
        follow: false,
      },
    };
  }

  if (article.status !== 'published' && isAdmin) {
    return {
      title: `[Prévia] ${generateSeoTitle(article)}`,
      robots: {
        index: false,
        follow: false,
      },
    };
  }

  // Title Tag enxuta (~50-62 chars) com palavra-chave primária à esquerda;
  // o RootLayout aplica o template "%s | Um Futuro Próximo"
  const seoTitle = generateSeoTitle(article);
  // Linha fina concisa (120-160 chars) para Meta Description e Google Discover
  const description = formatLeadSubtitle(article);
  const imageAlt = generateImageAlt(article);
  const canonicalUrl = `${siteUrl}/noticia/${article.slug}`;
  const publishedIso = toValidIso8601(article.published_at);
  const modifiedIso = toValidIso8601(article.updated_at || article.published_at);
  const absoluteImageUrl = article.image_url
    ? article.image_url.startsWith('http')
      ? article.image_url
      : `${siteUrl}${article.image_url.startsWith('/') ? '' : '/'}${article.image_url}`
    : null;

  return {
    title: seoTitle,
    description,
    authors: [{ name: article.author_name || 'Riccardo Malfer', url: `${siteUrl}/sobre` }],
    alternates: {
      canonical: canonicalUrl,
    },
    openGraph: {
      title: article.title,
      description,
      url: canonicalUrl,
      type: 'article',
      publishedTime: publishedIso,
      modifiedTime: modifiedIso,
      section: article.category_name,
      authors: [article.author_name || 'Riccardo Malfer'],
      images: absoluteImageUrl
        ? [
            {
              url: absoluteImageUrl,
              alt: imageAlt,
            },
          ]
        : [],
    },
    twitter: {
      card: 'summary_large_image',
      title: seoTitle,
      description,
      images: absoluteImageUrl ? [absoluteImageUrl] : [],
    },
  };
}

export const revalidate = 60;

export default async function ArticlePage({ params, searchParams }: ArticlePageProps) {
  const { slug } = await params;
  const resolvedSearch = searchParams ? await searchParams : {};
  const wantsPreview = resolvedSearch?.preview === '1';
  const isAdmin = wantsPreview ? Boolean(await getAdminSession()) : false;
  const article = await getArticleBySlug(slug, { includeInactive: isAdmin });

  if (!article || (article.status !== 'published' && !isAdmin)) {
    notFound();
  }

  const isAdminDraftPreview = article.status !== 'published' && isAdmin;

  const [related, trending, recentPool] = await Promise.all([
    getRelatedArticles(article.category_slug, article.slug, 3),
    getTrendingArticles(5),
    getPublishedArticles({ limit: 40 }),
  ]);

  const leadSubtitle = formatLeadSubtitle(article);
  const seoTitle = generateSeoTitle(article);
  const imageAlt = generateImageAlt(article);
  const highlights = extractArticleHighlights(article);
  const highlightsHeading = getHighlightsHeading(article);
  const enrichedHtmlContent = enrichArticleContentWithInternalLinks(
    article.content,
    article,
    recentPool
  );

  const wordCount = stripHtml(article.content).split(/\s+/).filter(Boolean).length;
  const publishedIso = toValidIso8601(article.published_at);
  const modifiedIso = toValidIso8601(article.updated_at || article.published_at);
  const canonicalUrl = `${siteUrl}/noticia/${article.slug}`;
  const absoluteImageUrl = article.image_url
    ? article.image_url.startsWith('http')
      ? article.image_url
      : `${siteUrl}${article.image_url.startsWith('/') ? '' : '/'}${article.image_url}`
    : `${siteUrl}/images/brand/og-thumbnail.png`;

  const articleCategories = getArticleCategories(article);
  const youtubeEmbedUrl = getYouTubeEmbedUrl(article.youtube_url);
  const youtubeWatchUrl = getYouTubeWatchUrl(article.youtube_url);
  const youtubeThumbUrl = getYouTubeThumbnailUrl(article.youtube_url);
  const isVideoThumbnailCover = Boolean(
    article.image_url &&
      (article.image_url.includes('/video-') ||
        article.image_url.includes('img.youtube.com') ||
        article.image_url.includes('thumbnail-with-play-button'))
  );

  const jsonLdArticle: Record<string, any> = {
    '@context': 'https://schema.org',
    '@type': ['NewsArticle', 'TechArticle'],
    headline: article.title,
    alternativeHeadline: seoTitle,
    description: leadSubtitle,
    image: [absoluteImageUrl],
    datePublished: publishedIso,
    dateModified: modifiedIso,
    articleSection: articleCategories.map((c) => c.name),
    inLanguage: 'pt-BR',
    isAccessibleForFree: true,
    wordCount,
    author: {
      '@type': 'Person',
      name: article.author_name || 'Riccardo Malfer',
      jobTitle: article.author_role || 'Editor & Especialista em IA',
      url: `${siteUrl}/sobre`,
      image: `${siteUrl}/images/author/riccardo-malfer.webp`,
      sameAs: ['https://www.linkedin.com/in/malfer/', 'https://twitter.com/rmalfer'],
    },
    publisher: {
      '@type': 'NewsMediaOrganization',
      name: 'Um Futuro Próximo',
      url: siteUrl,
      logo: {
        '@type': 'ImageObject',
        url: `${siteUrl}/images/brand/logo-512.png`,
      },
    },
    mainEntityOfPage: {
      '@type': 'WebPage',
      '@id': canonicalUrl,
    },
  };

  if (youtubeEmbedUrl) {
    jsonLdArticle.video = {
      '@type': 'VideoObject',
      name: article.title,
      description: leadSubtitle,
      thumbnailUrl: [youtubeThumbUrl || absoluteImageUrl],
      uploadDate: publishedIso,
      embedUrl: youtubeEmbedUrl,
      contentUrl: youtubeWatchUrl || article.youtube_url,
    };
  }

  if (article.audio_url) {
    jsonLdArticle.audio = {
      '@type': 'AudioObject',
      name: `Narração: ${article.title}`,
      description: leadSubtitle,
      contentUrl: article.audio_url,
      encodingFormat: 'audio/mpeg',
      inLanguage: 'pt-BR',
    };
  }

  const jsonLdBreadcrumb = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      {
        '@type': 'ListItem',
        position: 1,
        name: 'Início',
        item: siteUrl,
      },
      {
        '@type': 'ListItem',
        position: 2,
        name: article.category_name,
        item: `${siteUrl}/categoria/${article.category_slug}`,
      },
      {
        '@type': 'ListItem',
        position: 3,
        name: seoTitle,
        item: canonicalUrl,
      },
    ],
  };

  return (
    <>
      {/* Schema.org NewsArticle / TechArticle JSON-LD */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLdArticle) }}
      />
      {/* Schema.org BreadcrumbList JSON-LD */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLdBreadcrumb) }}
      />

      {/* Banner de Prévia Admin (somente para matérias inativas/rascunho) */}
      {isAdminDraftPreview && (
        <div className="mb-6 bg-amber-50 border border-amber-300 text-amber-950 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2">
            <Eye className="w-4 h-4 text-amber-600 shrink-0" />
            <span>
              <strong>Modo Prévia do Admin:</strong> esta matéria está <strong>Inativa</strong> ({article.status}) e ainda não está visível para visitantes públicos.
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href={`/futuroadmin/editar/${article.id}`}
              className="px-3 py-1.5 bg-amber-500 hover:bg-amber-600 text-black font-extrabold uppercase tracking-wider rounded-lg transition-colors"
            >
              Editar Matéria
            </Link>
            <Link
              href="/futuroadmin"
              className="px-3 py-1.5 bg-neutral-900 hover:bg-neutral-800 text-white font-bold uppercase tracking-wider rounded-lg transition-colors"
            >
              Painel Admin
            </Link>
          </div>
        </div>
      )}

      {/* Breadcrumb */}
      <nav
        aria-label="Breadcrumb"
        className="flex items-center gap-2 text-xs font-semibold text-neutral-500 mb-6 uppercase tracking-wider overflow-x-auto whitespace-nowrap py-1"
      >
        <Link href="/" className="hover:text-black">
          Início
        </Link>
        <ChevronRight className="w-3.5 h-3.5 text-neutral-400 shrink-0" />
        <Link
          href={`/categoria/${article.category_slug}`}
          className="hover:text-emerald-600 text-emerald-600"
        >
          {article.category_name}
        </Link>
        <ChevronRight className="w-3.5 h-3.5 text-neutral-400 shrink-0" />
        <span className="text-neutral-400 truncate max-w-xs">{article.title}</span>
      </nav>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
        {/* Main Article Content (8 cols) */}
        <article className="lg:col-span-8 space-y-8">
          {/* Header */}
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              {articleCategories.map((cat) => (
                <Link
                  key={cat.slug}
                  href={`/categoria/${cat.slug}`}
                  className={`inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider px-3 py-1 rounded transition-colors ${
                    cat.slug === 'especial'
                      ? 'bg-black text-emerald-400 hover:bg-neutral-800'
                      : 'bg-emerald-500 text-black hover:bg-emerald-400'
                  }`}
                >
                  {cat.slug === 'especial' && <Sparkles className="w-3 h-3" />}
                  <span>{cat.name}</span>
                </Link>
              ))}
              {youtubeEmbedUrl && (
                <span className="inline-flex items-center gap-1 bg-red-600 text-white text-xs font-black uppercase tracking-wider px-2.5 py-1 rounded">
                  <Play className="w-3 h-3 fill-current" />
                  <span>Com Vídeo</span>
                </span>
              )}
            </div>

            <h1 className="text-3xl sm:text-5xl font-black text-black tracking-tight leading-[1.12]">
              {article.title}
            </h1>

            {leadSubtitle && (
              <p className="lead subtitle text-lg sm:text-xl text-neutral-600 font-medium leading-relaxed">
                {leadSubtitle}
              </p>
            )}

            {/* Author Meta Card */}
            <div className="flex flex-wrap items-center justify-between gap-4 py-4 border-t border-neutral-200">
              <div className="flex items-center gap-3">
                <img
                  src="/images/author/riccardo-malfer.webp"
                  alt={article.author_name || 'Riccardo Malfer'}
                  width={44}
                  height={44}
                  className="w-11 h-11 rounded-full object-cover border-2 border-emerald-500 shrink-0"
                />
                <div>
                  <div className="text-sm font-black text-black flex items-center gap-1.5">
                    <Link href="/sobre" className="hover:text-emerald-600 transition-colors">
                      {article.author_name || 'Riccardo Malfer'}
                    </Link>
                    <span className="text-[10px] bg-neutral-100 text-neutral-600 px-1.5 py-0.5 rounded font-bold uppercase">
                      Autor
                    </span>
                  </div>
                  <div className="text-xs text-neutral-500 flex items-center gap-2 mt-0.5">
                    <time dateTime={publishedIso}>Publicado em {formatDate(article.published_at)}</time>
                    <span>•</span>
                    <span className="flex items-center gap-1">
                      <Clock className="w-3 h-3 text-neutral-400" />
                      {article.reading_time || '3 min de leitura'}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* Social Share */}
            <ShareButtons title={article.title} />

            {/* Também publicada nas Redes Sociais */}
            <SocialPostBadges article={article} variant="article" />

            {/* Player de Áudio da Matéria (Voz Clonada Riccardo Malfer via Cloudflare R2) */}
            {article.audio_url && (
              <ArticleAudioPlayer
                audioUrl={article.audio_url}
                durationSec={article.audio_meta?.duration_sec}
                voiceLabel={article.audio_meta?.voice || article.author_name || 'Riccardo Malfer'}
                articleTitle={article.title}
              />
            )}
          </div>

          {/* Featured Image (exibida quando não há vídeo ou quando a capa é distinta do thumbnail do vídeo) */}
          {article.image_url && (!youtubeEmbedUrl || !isVideoThumbnailCover) && (
            <figure className="space-y-2">
              <div className="relative aspect-[16/9] w-full overflow-hidden rounded-xl bg-neutral-100 shadow-sm">
                <SafeCoverImage
                  src={article.image_url}
                  fallbackSrc={getFallbackCoverUrl(article.category_slug, article.slug)}
                  alt={imageAlt}
                  className="w-full h-full object-cover"
                  loading="eager"
                />
              </div>
              <figcaption className="text-xs text-neutral-500 italic text-center">
                {seoTitle} —{' '}
                {article.image_url.startsWith('/images/')
                  ? 'Ilustração editorial / Um Futuro Próximo'
                  : 'Reprodução / Divulgação'}
              </figcaption>
            </figure>
          )}

          {/* YouTube Video Player (quando o artigo possui vídeo do YouTube) */}
          {youtubeEmbedUrl && (
            <YouTubeEmbed url={article.youtube_url} title={article.title} />
          )}

          {/* Destaques da Notícia (Bullet Points para SEO / GEO / Featured Snippets) */}
          {highlights.length > 0 && (
            <aside
              aria-label="Destaques da Notícia"
              className="bg-emerald-50/60 border-l-4 border-emerald-500 rounded-r-xl p-5 sm:p-6 my-6"
            >
              <h2 className="text-xs font-black uppercase tracking-wider text-emerald-900 flex items-center gap-2 mb-3">
                <Sparkles className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>{highlightsHeading}</span>
              </h2>
              <ul className="space-y-2.5 text-sm text-emerald-950 leading-relaxed list-disc pl-5 marker:text-emerald-600">
                {highlights.map((item, idx) => (
                  <li key={idx} className="pl-1">
                    <strong className="font-extrabold text-black">{item.label}:</strong>{' '}
                    <span className="font-medium text-emerald-950">{item.text}</span>
                  </li>
                ))}
              </ul>
            </aside>
          )}

          {/* Article HTML Content */}
          <div
            className="article-body"
            dangerouslySetInnerHTML={{ __html: enrichedHtmlContent }}
          />

          {/* In-Article AdSense Banner */}
          <AdSenseSlot slotId="article_in_feed" format="fluid" label="PUBLICIDADE RECOMENDADA" />

          {/* Fonte Original Box */}
          {article.source_url && (
            <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-6 my-8 space-y-3">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-neutral-700">
                <ExternalLink className="w-4 h-4 text-emerald-600" />
                <span>Fonte Oficial & Referência</span>
              </div>
              <p className="text-xs text-neutral-600">
                Esta matéria foi elaborada e analisada com base nas informações originais publicadas em:
              </p>
              <a
                href={article.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 text-sm font-bold text-emerald-700 hover:text-emerald-900 bg-emerald-50 hover:bg-emerald-100 px-4 py-2.5 rounded-lg border border-emerald-200 break-all transition-colors"
              >
                <span className="truncate max-w-md">{article.source_url}</span>
                <ExternalLink className="w-4 h-4 shrink-0" />
              </a>
            </div>
          )}

          {/* Author Bio Box */}
          <div className="bg-black text-white rounded-2xl p-6 sm:p-8 flex flex-col sm:flex-row items-start sm:items-center gap-6 my-12 border-b-4 border-emerald-500">
            <img
              src="/images/author/riccardo-malfer.webp"
              alt="Riccardo Malfer — Editor do Portal Um Futuro Próximo"
              width={80}
              height={80}
              className="w-20 h-20 rounded-full object-cover border-2 border-emerald-500 shrink-0 shadow-md"
            />
            <div className="space-y-2">
              <div className="flex items-center gap-3">
                <Link
                  href="/sobre"
                  className="text-lg font-black text-white hover:text-emerald-400 transition-colors"
                >
                  Riccardo Malfer
                </Link>
                <span className="text-[11px] bg-neutral-800 text-emerald-400 px-2 py-0.5 rounded font-bold uppercase">
                  Editor do Portal
                </span>
              </div>
              <p className="text-xs sm:text-sm text-neutral-300 leading-relaxed">
                Especialista em inteligência artificial aplicada, modelos locais, robótica corporificada e engenharia de software. Fundador e editor do portal Um Futuro Próximo, em São Paulo (SP).
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  href="/sobre"
                  className="text-xs font-bold text-emerald-400 hover:underline"
                >
                  Sobre o editor
                </Link>
                <span className="text-neutral-600">•</span>
                <a
                  href="https://www.linkedin.com/in/malfer/"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-bold text-neutral-300 hover:text-emerald-400 transition-colors"
                >
                  LinkedIn
                </a>
                <span className="text-neutral-600">•</span>
                <a
                  href="https://twitter.com/rmalfer"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-bold text-neutral-300 hover:text-emerald-400 transition-colors"
                >
                  X (Twitter)
                </a>
              </div>
            </div>
          </div>

          {/* Related Articles */}
          {related.length > 0 && (
            <section className="pt-8 border-t border-neutral-200 space-y-6">
              <h2 className="text-lg font-black uppercase tracking-tight text-black">
                Leia Também em {article.category_name}
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-6">
                {related.map((item) => (
                  <ArticleCard key={item.id || item.slug} article={item} layout="vertical" />
                ))}
              </div>
            </section>
          )}
        </article>

        {/* Sidebar (4 cols) */}
        <div className="lg:col-span-4">
          <div className="sticky top-24">
            <Sidebar trendingArticles={trending} />
          </div>
        </div>
      </div>
    </>
  );
}
