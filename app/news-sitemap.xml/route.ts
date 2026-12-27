import { NextResponse } from 'next/server';
import { getPublishedArticles } from '@/lib/supabase';
import { buildGoogleNewsSitemapXml } from '@/lib/feeds';

export const revalidate = 60;

export async function GET() {
  const articles = await getPublishedArticles({ limit: 100 });
  const xml = buildGoogleNewsSitemapXml(articles);

  return new NextResponse(xml, {
    status: 200,
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=120, stale-while-revalidate=600',
    },
  });
}
