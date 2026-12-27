import React from 'react';
import { Metadata } from 'next';
import { getPodcastHubState, getPublishedPodcastEpisodes } from '@/lib/podcast';
import { SITE_URL } from '@/lib/utils';
import { PodcastHubClient } from '@/components/PodcastHubClient';

export const revalidate = 60;

export const metadata: Metadata = {
  title: 'Podcast & Feeds RSS — IA, Robótica Humanoide e Tecnologias Emergentes',
  description:
    'Ouça o podcast oficial Um Futuro Próximo na voz de Riccardo Malfer e acesse os feeds RSS para Apple Podcasts, Spotify e agregadores de notícias.',
  alternates: {
    canonical: `${SITE_URL}/podcast`,
    types: {
      'application/rss+xml': `${SITE_URL}/podcast/feed.xml`,
    },
  },
};

export default async function PodcastPage() {
  const [hub, mainData] = await Promise.all([
    getPodcastHubState(),
    getPublishedPodcastEpisodes('principal'),
  ]);

  return (
    <PodcastHubClient
      show={mainData.show}
      dossiesShow={hub.shows.dossies}
      episodes={mainData.episodes}
      siteUrl={SITE_URL}
    />
  );
}
