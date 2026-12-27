import { NextResponse } from 'next/server';
import { getPublishedPodcastEpisodes } from '@/lib/podcast';
import { buildPodcastRssXml } from '@/lib/feeds';

export const revalidate = 60;

export async function GET() {
  const { show, episodes } = await getPublishedPodcastEpisodes('principal');
  const xml = buildPodcastRssXml({ show, episodes });

  return new NextResponse(xml, {
    status: 200,
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=60, stale-while-revalidate=300',
    },
  });
}
