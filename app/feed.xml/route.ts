import { NextResponse } from 'next/server';
import { getPublishedArticles } from '@/lib/supabase';
import { getCategoryNameBySlug } from '@/lib/article-meta';
import { buildArticlesRssXml } from '@/lib/feeds';
import { SITE_URL } from '@/lib/utils';

export const revalidate = 60;

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const categorySlug = searchParams.get('category')?.trim().toLowerCase() || '';

  const articles = await getPublishedArticles({
    limit: 50,
    categorySlug: categorySlug || undefined,
  });

  const catName = categorySlug ? getCategoryNameBySlug(categorySlug) : null;
  const feedUrl = categorySlug
    ? `${SITE_URL}/categoria/${categorySlug}/feed.xml`
    : `${SITE_URL}/feed.xml`;

  const xml = buildArticlesRssXml({
    articles,
    feedUrl,
    title: catName
      ? `Um Futuro Próximo — ${catName}`
      : 'Um Futuro Próximo — Inteligência Artificial, Robôs Humanoides & Tecnologias Emergentes',
    siteLink: categorySlug ? `${SITE_URL}/categoria/${categorySlug}` : SITE_URL,
  });

  return new NextResponse(xml, {
    status: 200,
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=120, stale-while-revalidate=600',
    },
  });
}
