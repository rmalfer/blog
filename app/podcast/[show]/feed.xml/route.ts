import { NextResponse } from 'next/server';
import { getPublishedPodcastEpisodes } from '@/lib/podcast';
import { PodcastShowSlug } from '@/lib/podcast-types';
import { buildPodcastRssXml } from '@/lib/feeds';

export const revalidate = 60;

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ show: string }> }
) {
  const { show: rawShow } = await params;
  const showSlug: PodcastShowSlug =
    rawShow === 'dossies' ? 'dossies' : 'principal';

  const { show, episodes } = await getPublishedPodcastEpisodes(showSlug);
  const xml = buildPodcastRssXml({ show, episodes });

  return new NextResponse(xml, {
    status: 200,
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=60, stale-while-revalidate=300',
    },
  });
}
