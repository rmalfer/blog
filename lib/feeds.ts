import { Article } from './types';
import { formatLeadSubtitle, stripHtml } from './seo';
import { SITE_URL } from './utils';
import { PodcastEpisode, PodcastShowConfig } from './podcast-types';

export function escapeXml(value: string | null | undefined): string {
  if (!value) return '';
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

export function wrapCdata(html: string | null | undefined): string {
  const safe = (html || '').replace(/]]>/g, ']]]]><![CDATA[>');
  return `<![CDATA[${safe}]]>`;
}

export function toRfc2822Date(dateInput?: string | Date | null): string {
  if (!dateInput) return new Date().toUTCString();
  const d = dateInput instanceof Date ? dateInput : new Date(dateInput);
  return isNaN(d.getTime()) ? new Date().toUTCString() : d.toUTCString();
}

export function toIso8601(dateInput?: string | Date | null): string {
  if (!dateInput) return new Date().toISOString();
  const d = dateInput instanceof Date ? dateInput : new Date(dateInput);
  return isNaN(d.getTime()) ? new Date().toISOString() : d.toISOString();
}

export function formatItunesDuration(secondsInput?: number | null): string {
  const total = Math.max(1, Math.round(Number(secondsInput || 0)));
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function toAbsolutePortalUrl(urlOrPath?: string | null): string | null {
  if (!urlOrPath) return null;
  const trimmed = urlOrPath.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) {
    return trimmed;
  }
  return `${SITE_URL}${trimmed.startsWith('/') ? '' : '/'}${trimmed}`;
}

/**
 * Gera o Feed RSS 2.0 oficial do portal (geral ou filtrado por categoria).
 */
export function buildArticlesRssXml(options: {
  articles: Article[];
  feedUrl: string;
  title?: string;
  description?: string;
  siteLink?: string;
}): string {
  const {
    articles,
    feedUrl,
    title = 'Um Futuro Próximo — Inteligência Artificial, Robôs Humanoides & Tecnologias Emergentes',
    description = 'Reportagens, guias técnicos e análises sobre Inteligência Artificial, Robótica Humanoide, Saúde & Biotec, Exploração Espacial e Startups. Editado por Riccardo Malfer.',
    siteLink = SITE_URL,
  } = options;

  const lastBuildDate =
    articles.length > 0
      ? toRfc2822Date(articles[0].updated_at || articles[0].published_at)
      : toRfc2822Date();

  const itemsXml = articles
    .map((article) => {
      const articleUrl = `${SITE_URL}/noticia/${article.slug}`;
      const lead = formatLeadSubtitle(article);
      const pubDate = toRfc2822Date(article.published_at);
      const imageUrl = toAbsolutePortalUrl(article.image_url);
      const categories = Array.from(
        new Set([article.category_name, ...(article.categories || [])].filter(Boolean))
      );

      const catTags = categories
        .map((c) => `      <category>${escapeXml(c)}</category>`)
        .join('\n');

      const mediaTag = imageUrl
        ? `\n      <media:content url="${escapeXml(imageUrl)}" medium="image" />`
        : '';

      const enclosureTag =
        article.audio_url && article.audio_url.startsWith('https://')
          ? `\n      <enclosure url="${escapeXml(article.audio_url)}" length="${Math.max(
              1024,
              Number(article.audio_meta?.bytes || 0)
            )}" type="audio/mpeg" />`
          : '';

      const htmlFooter = `<hr/><p>Leia a reportagem completa no portal <a href="${escapeXml(
        articleUrl
      )}">Um Futuro Próximo</a>.</p>`;

      return `    <item>
      <title>${escapeXml(article.title)}</title>
      <link>${escapeXml(articleUrl)}</link>
      <guid isPermaLink="true">${escapeXml(articleUrl)}</guid>
      <pubDate>${pubDate}</pubDate>
      <dc:creator>${escapeXml(article.author_name || 'Riccardo Malfer')}</dc:creator>
${catTags}
      <description>${escapeXml(lead)}</description>
      <content:encoded>${wrapCdata(`${article.content}${htmlFooter}`)}</content:encoded>${mediaTag}${enclosureTag}
    </item>`;
    })
    .join('\n');

  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
  xmlns:atom="http://www.w3.org/2005/Atom"
  xmlns:content="http://purl.org/rss/1.0/modules/content/"
  xmlns:dc="http://purl.org/dc/elements/1.1/"
  xmlns:media="http://search.yahoo.com/mrss/">
  <channel>
    <title>${escapeXml(title)}</title>
    <link>${escapeXml(siteLink)}</link>
    <atom:link href="${escapeXml(feedUrl)}" rel="self" type="application/rss+xml" />
    <description>${escapeXml(description)}</description>
    <language>pt-BR</language>
    <copyright>${escapeXml(`© ${new Date().getFullYear()} Um Futuro Próximo — Riccardo Malfer`)}</copyright>
    <managingEditor>rmalfer@gmail.com (Riccardo Malfer)</managingEditor>
    <lastBuildDate>${lastBuildDate}</lastBuildDate>
    <ttl>30</ttl>
    <image>
      <url>${escapeXml(`${SITE_URL}/images/podcast/show-cover-3000.jpg`)}</url>
      <title>${escapeXml(title)}</title>
      <link>${escapeXml(siteLink)}</link>
    </image>
${itemsXml}
  </channel>
</rss>`;
}

/**
 * Gera Sitemap XML no padrão oficial Google News (sitemap-news/0.9).
 */
export function buildGoogleNewsSitemapXml(articles: Article[]): string {
  // Diretriz oficial Google News Sitemap: incluir apenas publicações das últimas 48 horas
  const cutoffMs = Date.now() - 48 * 60 * 60 * 1000;
  const recent = articles
    .filter((article) => {
      const ts = new Date(article.published_at).getTime();
      return !isNaN(ts) && ts >= cutoffMs;
    })
    .slice(0, 100);

  const urlsXml = recent
    .map((article) => {
      const loc = `${SITE_URL}/noticia/${article.slug}`;
      const pubIso = toIso8601(article.published_at);
      return `  <url>
    <loc>${escapeXml(loc)}</loc>
    <lastmod>${escapeXml(toIso8601(article.updated_at || article.published_at))}</lastmod>
    <news:news>
      <news:publication>
        <news:name>Um Futuro Próximo</news:name>
        <news:language>pt</news:language>
      </news:publication>
      <news:publication_date>${escapeXml(pubIso)}</news:publication_date>
      <news:title>${escapeXml(article.title)}</news:title>
    </news:news>
  </url>`;
    })
    .join('\n');

  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset
  xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
  xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
${urlsXml}
</urlset>`;
}

/**
 * Gera Feed RSS 2.0 de Podcast 100% compatível com Apple Podcasts Connect, Spotify for Creators e Podcast Index 2.0.
 */
export function buildPodcastRssXml(options: {
  show: PodcastShowConfig;
  episodes: PodcastEpisode[];
}): string {
  const { show, episodes } = options;

  const lastBuildDate =
    episodes.length > 0 ? toRfc2822Date(episodes[0].published_at) : toRfc2822Date();

  const categoriesXml = show.categories
    .map((c) => {
      if (c.subcategory) {
        return `    <itunes:category text="${escapeXml(c.category)}">
      <itunes:category text="${escapeXml(c.subcategory)}" />
    </itunes:category>`;
      }
      return `    <itunes:category text="${escapeXml(c.category)}" />`;
    })
    .join('\n');

  const itemsXml = episodes
    .map((ep) => {
      const plainSummary = stripHtml(ep.summary || ep.show_notes_html || ep.title).slice(0, 3900);
      const htmlNotes = ep.show_notes_html || `<p>${escapeXml(plainSummary)}</p>`;
      const byteLength = Math.max(1024, Math.round(Number(ep.audio_bytes || 0)));
      const durationFormatted = formatItunesDuration(ep.duration_sec);
      const coverHref = ep.cover_url || show.cover_url;
      const epNumberTag =
        typeof ep.episode_number === 'number' && ep.episode_number > 0
          ? `\n      <itunes:episode>${ep.episode_number}</itunes:episode>`
          : '';
      const seasonTag =
        typeof ep.season_number === 'number' && ep.season_number > 0
          ? `\n      <itunes:season>${ep.season_number}</itunes:season>`
          : '';

      return `    <item>
      <title>${escapeXml(ep.title)}</title>
      <itunes:title>${escapeXml(ep.title)}</itunes:title>
      <link>${escapeXml(ep.link_url || show.website_url)}</link>
      <guid isPermaLink="false">${escapeXml(ep.guid || ep.id)}</guid>
      <pubDate>${toRfc2822Date(ep.published_at)}</pubDate>
      <itunes:author>${escapeXml(show.author)}</itunes:author>
      <itunes:episodeType>${escapeXml(ep.episode_type || 'full')}</itunes:episodeType>${seasonTag}${epNumberTag}
      <itunes:duration>${durationFormatted}</itunes:duration>
      <itunes:explicit>${ep.explicit ? 'true' : 'false'}</itunes:explicit>
      <itunes:image href="${escapeXml(coverHref)}" />
      <description>${escapeXml(plainSummary)}</description>
      <itunes:summary>${escapeXml(plainSummary)}</itunes:summary>
      <content:encoded>${wrapCdata(htmlNotes)}</content:encoded>
      <enclosure url="${escapeXml(ep.audio_url)}" length="${byteLength}" type="audio/mpeg" />
    </item>`;
    })
    .join('\n');

  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
  xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
  xmlns:content="http://purl.org/rss/1.0/modules/content/"
  xmlns:atom="http://www.w3.org/2005/Atom"
  xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <title>${escapeXml(show.title)}</title>
    <link>${escapeXml(show.website_url)}</link>
    <atom:link href="${escapeXml(show.feed_url)}" rel="self" type="application/rss+xml" />
    <language>${escapeXml(show.language || 'pt-BR')}</language>
    <copyright>${escapeXml(show.copyright)}</copyright>
    <lastBuildDate>${lastBuildDate}</lastBuildDate>
    <generator>Um Futuro Proximo Podcast Engine v1.0</generator>
    <itunes:author>${escapeXml(show.author)}</itunes:author>
    <itunes:subtitle>${escapeXml(show.subtitle.slice(0, 250))}</itunes:subtitle>
    <description>${escapeXml(show.description)}</description>
    <itunes:summary>${escapeXml(show.description)}</itunes:summary>
    <itunes:type>${escapeXml(show.itunes_type || 'episodic')}</itunes:type>
    <itunes:explicit>${show.explicit ? 'true' : 'false'}</itunes:explicit>
    <podcast:locked owner="${escapeXml(show.owner_email)}">no</podcast:locked>
    <itunes:owner>
      <itunes:name>${escapeXml(show.owner_name)}</itunes:name>
      <itunes:email>${escapeXml(show.owner_email)}</itunes:email>
    </itunes:owner>
    <itunes:image href="${escapeXml(show.cover_url)}" />
    <image>
      <url>${escapeXml(show.cover_url)}</url>
      <title>${escapeXml(show.title)}</title>
      <link>${escapeXml(show.website_url)}</link>
    </image>
${categoriesXml}
${itemsXml}
  </channel>
</rss>`;
}
