'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Check, Copy, Headphones, Radio, Rss, Sparkles } from 'lucide-react';
import { PodcastEpisode, PodcastShowConfig } from '@/lib/podcast-types';
import { ArticleAudioPlayer } from './ArticleAudioPlayer';
import { formatDate } from '@/lib/utils';

interface PodcastHubClientProps {
  show: PodcastShowConfig;
  dossiesShow: PodcastShowConfig;
  episodes: PodcastEpisode[];
  siteUrl: string;
}

export function PodcastHubClient({
  show,
  dossiesShow,
  episodes,
  siteUrl,
}: PodcastHubClientProps) {
  const [copiedUrl, setCopiedUrl] = useState<string | null>(null);

  const handleCopy = async (url: string) => {
    try {
      await navigator.clipboard.writeText(url);
      setCopiedUrl(url);
      setTimeout(() => setCopiedUrl(null), 2500);
    } catch {
      // fallback silencioso
    }
  };

  const feedsList = [
    {
      label: 'Podcast Oficial (Apple & Spotify)',
      desc: 'Feed RSS 2.0 com áudio MP3 e tags iTunes/Spotify',
      url: show.feed_url,
      badge: 'PODCAST',
    },
    {
      label: 'Podcast Dossiês & Engenharia',
      desc: 'Feed dedicado a guias técnicos aprofundados',
      url: dossiesShow.feed_url,
      badge: 'DEEP DIVE',
    },
    {
      label: 'Feed RSS Geral de Notícias',
      desc: 'Todas as reportagens publicadas em tempo real',
      url: `${siteUrl}/feed.xml`,
      badge: 'PORTAL RSS',
    },
    {
      label: 'RSS — Inteligência Artificial',
      desc: 'Somente matérias de IA, LLMs e Agentes',
      url: `${siteUrl}/categoria/inteligencia-artificial/feed.xml`,
      badge: 'EDITORIA',
    },
    {
      label: 'RSS — Robôs Humanoides',
      desc: 'Somente matérias de robótica bípede e física',
      url: `${siteUrl}/categoria/robos-humanoides/feed.xml`,
      badge: 'EDITORIA',
    },
    {
      label: 'RSS — Saúde & Biotec',
      desc: 'Somente matérias de biotecnologia e inovação médica',
      url: `${siteUrl}/categoria/saude-biotec/feed.xml`,
      badge: 'EDITORIA',
    },
    {
      label: 'RSS — Exploração Espacial',
      desc: 'Somente matérias de foguetes, satélites e missões espaciais',
      url: `${siteUrl}/categoria/exploracao-espacial/feed.xml`,
      badge: 'EDITORIA',
    },
    {
      label: 'Google News XML Sitemap',
      desc: 'Índice estruturado para Google News & Discover',
      url: `${siteUrl}/news-sitemap.xml`,
      badge: 'SEO / NEWS',
    },
  ];

  return (
    <div className="space-y-12">
      {/* Hero Podcast Show */}
      <section className="bg-gradient-to-br from-neutral-950 via-neutral-900 to-black text-white rounded-2xl p-6 sm:p-10 border border-neutral-800 border-b-4 border-b-emerald-500 shadow-lg">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
          <div className="lg:col-span-4 flex justify-center lg:justify-start">
            <img
              src={show.cover_url}
              alt={`Capa do Podcast ${show.title}`}
              width={340}
              height={340}
              className="w-64 h-64 sm:w-80 sm:h-80 rounded-2xl object-cover border border-neutral-700 shadow-2xl"
            />
          </div>

          <div className="lg:col-span-8 space-y-5">
            <div className="inline-flex items-center gap-2 bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 text-xs font-black uppercase tracking-widest px-3.5 py-1.5 rounded-full">
              <Radio className="w-3.5 h-3.5" />
              <span>Podcast Oficial & Central de Feeds</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white leading-tight">
              {show.title}
            </h1>

            <p className="text-neutral-300 text-base sm:text-lg leading-relaxed max-w-2xl">
              {show.description}
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-2">
              <button
                type="button"
                onClick={() => handleCopy(show.feed_url)}
                className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-black font-extrabold text-xs uppercase tracking-wider px-5 py-3 rounded-lg transition-all"
              >
                {copiedUrl === show.feed_url ? (
                  <>
                    <Check className="w-4 h-4" />
                    <span>Feed RSS Copiado!</span>
                  </>
                ) : (
                  <>
                    <Rss className="w-4 h-4" />
                    <span>Copiar RSS do Podcast</span>
                  </>
                )}
              </button>

              <a
                href={show.feed_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 bg-neutral-800 hover:bg-neutral-700 text-white font-bold text-xs uppercase tracking-wider px-5 py-3 rounded-lg border border-neutral-700 transition-all"
              >
                <span>Abrir XML Bruto</span>
              </a>

              {show.apple_podcasts_url && (
                <a
                  href={show.apple_podcasts_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 bg-white text-black font-extrabold text-xs uppercase tracking-wider px-5 py-3 rounded-lg hover:bg-neutral-200 transition-all"
                >
                  <Headphones className="w-4 h-4 text-purple-600" />
                  <span>Apple Podcasts</span>
                </a>
              )}

              {show.spotify_url && (
                <a
                  href={show.spotify_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 bg-[#1DB954] text-black font-extrabold text-xs uppercase tracking-wider px-5 py-3 rounded-lg hover:opacity-90 transition-all"
                >
                  <Headphones className="w-4 h-4" />
                  <span>Spotify</span>
                </a>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Episodes List */}
      <section className="space-y-6">
        <div className="flex items-center justify-between border-b-2 border-black pb-3">
          <div className="flex items-center gap-2.5">
            <Headphones className="w-5 h-5 text-emerald-600" />
            <h2 className="text-xl font-black uppercase tracking-tight text-black">
              Episódios Publicados ({episodes.length})
            </h2>
          </div>
          <span className="text-xs font-bold text-neutral-500 uppercase tracking-wider">
            Voz & Curadoria: Riccardo Malfer
          </span>
        </div>

        {episodes.length === 0 ? (
          <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-8 text-center text-neutral-600 text-sm">
            Os primeiros episódios estão sendo processados. Assine o Feed RSS acima para receber automaticamente.
          </div>
        ) : (
          <div className="space-y-6">
            {episodes.map((ep) => (
              <article
                key={ep.id}
                id={ep.slug}
                className="bg-white border border-neutral-200 rounded-2xl p-6 sm:p-8 shadow-sm space-y-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-[11px] font-black uppercase tracking-wider px-2.5 py-1 rounded ${
                        ep.episode_type === 'trailer'
                          ? 'bg-black text-emerald-400'
                          : ep.format_kind === 'deep_dive'
                            ? 'bg-cyan-950 text-cyan-300'
                            : 'bg-emerald-500 text-black'
                      }`}
                    >
                      {ep.episode_type === 'trailer'
                        ? 'Trailer Oficial'
                        : ep.format_kind === 'deep_dive'
                          ? `Dossiê Técnico${ep.episode_number ? ` #${ep.episode_number}` : ''}`
                          : `Radar Um Futuro Próximo${ep.episode_number ? ` #${ep.episode_number}` : ''}`}
                    </span>
                    <span className="text-xs text-neutral-500 font-semibold">
                      {formatDate(ep.published_at)}
                    </span>
                  </div>
                </div>

                <h3 className="text-xl sm:text-2xl font-black text-black leading-snug">
                  {ep.title}
                </h3>

                <p className="text-sm sm:text-base text-neutral-600 leading-relaxed">
                  {ep.summary}
                </p>

                <ArticleAudioPlayer
                  audioUrl={ep.audio_url}
                  durationSec={ep.duration_sec}
                  voiceLabel="Riccardo Malfer"
                  articleTitle={ep.title}
                />

                {ep.article_slugs && ep.article_slugs.length > 0 && (
                  <div className="pt-2 flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-neutral-500">
                      Matérias citadas neste episódio:
                    </span>
                    {ep.article_slugs.map((slug) => (
                      <Link
                        key={slug}
                        href={`/noticia/${slug}`}
                        className="text-xs font-bold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-3 py-1 rounded-full transition-colors"
                      >
                        Ler matéria →
                      </Link>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Feeds Directory */}
      <section className="bg-neutral-50 border border-neutral-200 rounded-2xl p-6 sm:p-8 space-y-6">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-1.5 text-emerald-700 text-xs font-black uppercase tracking-wider">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Distribuição Aberta & Agregadores</span>
          </div>
          <h2 className="text-xl sm:text-2xl font-black text-black">
            Diretório Oficial de Feeds RSS & Podcast XML
          </h2>
          <p className="text-sm text-neutral-600">
            Use os endereços abaixo em leitores RSS (Feedly, Inoreader), Apple Podcasts Connect, Spotify for Creators ou automações.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {feedsList.map((f) => (
            <div
              key={f.url}
              className="bg-white border border-neutral-200 rounded-xl p-4 flex flex-col justify-between gap-3"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="text-sm font-black text-black">{f.label}</span>
                  <span className="text-[10px] font-black uppercase tracking-wider px-2 py-0.5 rounded bg-neutral-900 text-emerald-400">
                    {f.badge}
                  </span>
                </div>
                <p className="text-xs text-neutral-500">{f.desc}</p>
              </div>

              <div className="flex items-center justify-between gap-2 bg-neutral-50 border border-neutral-200 rounded-lg px-3 py-2">
                <code className="text-xs text-neutral-700 truncate">{f.url}</code>
                <button
                  type="button"
                  onClick={() => handleCopy(f.url)}
                  className="inline-flex items-center gap-1 text-xs font-bold text-emerald-700 hover:text-emerald-900 shrink-0"
                >
                  {copiedUrl === f.url ? (
                    <>
                      <Check className="w-3.5 h-3.5" />
                      <span>Copiado</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copiar</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
