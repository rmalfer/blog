import { NextResponse } from 'next/server';
import { getPublishedArticles } from '@/lib/supabase';
import { getCategoryNameBySlug } from '@/lib/article-meta';
import { buildArticlesRssXml } from '@/lib/feeds';
import { SITE_URL } from '@/lib/utils';

export const revalidate = 60;

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ slug: string }> }
) {
  const { slug } = await params;
  const safeSlug = (slug || '').trim().toLowerCase();
  const articles = await getPublishedArticles({
    limit: 50,
    categorySlug: safeSlug,
  });

  const catName = getCategoryNameBySlug(safeSlug);
  const xml = buildArticlesRssXml({
    articles,
    feedUrl: `${SITE_URL}/categoria/${safeSlug}/feed.xml`,
    title: `Um Futuro Próximo — ${catName}`,
    description: `Feed RSS oficial da editoria ${catName} no portal Um Futuro Próximo, por Riccardo Malfer.`,
    siteLink: `${SITE_URL}/categoria/${safeSlug}`,
  });

  return new NextResponse(xml, {
    status: 200,
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=120, stale-while-revalidate=600',
    },
  });
}
