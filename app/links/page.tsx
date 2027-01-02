import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { getPublishedArticles } from '@/lib/supabase';
import { SITE_URL, formatDate } from '@/lib/utils';
import { SocialPostBadges } from '@/components/SocialPostBadges';
import { ArrowUpRight, Globe, Sparkles } from 'lucide-react';

export const revalidate = 60;

export const metadata: Metadata = {
  title: 'Matérias das Redes Sociais (@umfuturoproximonews)',
  description:
    'Acesse diretamente as reportagens completas comentadas nos vídeos do Instagram e TikTok @umfuturoproximonews — Portal Um Futuro Próximo.',
  alternates: {
    canonical: `${SITE_URL}/links`,
  },
};

export default async function SocialLinksBioPage() {
  const articles = await getPublishedArticles({ limit: 18 });

  return (
    <div className="max-w-2xl mx-auto py-4 px-2 sm:px-0 space-y-6">
      {/* Perfil / Hero Bio Card */}
      <div className="bg-neutral-950 text-white rounded-2xl p-6 sm:p-8 border-b-4 border-emerald-500 text-center space-y-3 shadow-lg">
        <img
          src="/images/brand/logo.png"
          alt="Logo Um Futuro Próximo"
          width={68}
          height={68}
          className="w-16 h-16 mx-auto rounded-2xl object-cover shadow-md ring-2 ring-emerald-500/40"
        />
        <div className="inline-flex items-center gap-1.5 bg-neutral-900 border border-neutral-800 text-emerald-400 text-[11px] font-bold uppercase tracking-wider px-3 py-1 rounded-full">
          <Sparkles className="w-3.5 h-3.5" />
          <span>@umfuturoproximonews</span>
        </div>
        <h1 className="text-2xl sm:text-3xl font-black tracking-tight text-white">
          Um Futuro<span className="text-emerald-500">.</span>Próximo
        </h1>
        <p className="text-neutral-400 text-xs sm:text-sm max-w-md mx-auto leading-relaxed">
          Toque na notícia que você viu no <strong className="text-white">Instagram</strong>,{' '}
          <strong className="text-white">TikTok</strong>, <strong className="text-white">YouTube Shorts</strong> ou{' '}
          <strong className="text-white">X</strong> para ler a reportagem completa.
        </p>

        <div className="pt-2 flex flex-wrap items-center justify-center gap-2.5">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 bg-emerald-500 hover:bg-emerald-400 text-black font-extrabold text-xs uppercase tracking-wider px-4 py-2.5 rounded-lg transition-colors"
          >
            <Globe className="w-3.5 h-3.5" />
            <span>Abrir Capa do Portal</span>
          </Link>
          <a
            href="https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-purple-950/70 hover:bg-purple-900 border border-purple-500/50 text-purple-100 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>Apple Podcasts</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-purple-300" />
          </a>
          <a
            href="https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-[#1DB954]/20 hover:bg-[#1DB954]/35 border border-[#1DB954]/50 text-emerald-100 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>Spotify</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-[#1DB954]" />
          </a>
          <a
            href="https://www.instagram.com/umfuturoproximonews/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-neutral-900 hover:bg-neutral-800 border border-neutral-800 text-neutral-200 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>Instagram</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400" />
          </a>
          <a
            href="https://www.tiktok.com/@umfuturoproximonews"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-neutral-900 hover:bg-neutral-800 border border-neutral-800 text-neutral-200 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>TikTok</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400" />
          </a>
          <a
            href="https://www.youtube.com/@umfuturoproximonewsletter"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-neutral-900 hover:bg-neutral-800 border border-neutral-800 text-neutral-200 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>YouTube</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400" />
          </a>
          <a
            href="https://x.com/umfuturoproximo"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 bg-neutral-900 hover:bg-neutral-800 border border-neutral-800 text-neutral-200 font-bold text-xs px-3.5 py-2.5 rounded-lg transition-colors"
          >
            <span>X (@umfuturoproximo)</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400" />
          </a>
        </div>
      </div>

      {/* Lista de Notícias Recentes para Clique Rápido Mobile */}
      <div className="space-y-3">
        <div className="flex items-center justify-between px-1">
          <h2 className="text-xs font-black uppercase tracking-widest text-neutral-500">
            Últimas Reportagens Publicadas
          </h2>
          <span className="text-[11px] font-semibold text-emerald-600">
            Atualizado em tempo real
          </span>
        </div>

        {articles.map((article) => (
          <div
            key={article.id}
            className="group bg-white hover:bg-neutral-50 border border-neutral-200 hover:border-emerald-500 rounded-xl p-3 transition-all shadow-sm space-y-2.5"
          >
            <Link
              href={`/noticia/${article.slug}`}
              className="flex items-center gap-3.5"
            >
              {article.image_url ? (
                <img
                  src={article.image_url}
                  alt={article.title}
                  className="w-20 h-20 sm:w-24 sm:h-20 object-cover rounded-lg shrink-0 bg-neutral-100"
                  loading="lazy"
                />
              ) : (
                <div className="w-20 h-20 sm:w-24 sm:h-20 rounded-lg shrink-0 bg-neutral-950 text-emerald-400 font-black flex items-center justify-center text-xl">
                  U
                </div>
              )}

              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-2 text-[10px] font-extrabold uppercase tracking-wider text-emerald-600">
                  <span>{article.category_name}</span>
                  {article.published_at && (
                    <>
                      <span className="text-neutral-300">•</span>
                      <span className="text-neutral-400 font-semibold">
                        {formatDate(article.published_at)}
                      </span>
                    </>
                  )}
                </div>
                <h3 className="text-sm sm:text-base font-extrabold text-neutral-900 group-hover:text-emerald-700 leading-snug line-clamp-2">
                  {article.title}
                </h3>
              </div>

              <ArrowUpRight className="w-5 h-5 text-neutral-400 group-hover:text-emerald-500 shrink-0" />
            </Link>

            <SocialPostBadges article={article} variant="compact" />
          </div>
        ))}
      </div>
    </div>
  );
}
