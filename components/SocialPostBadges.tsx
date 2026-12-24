import React from 'react';
import { Article, SocialPlatform } from '@/lib/types';
import { getAllSocialEntries, getPublishedSocialLinks } from '@/lib/article-meta';
import { ArrowUpRight, Clock } from 'lucide-react';

export function SocialPlatformIcon({
  platform,
  className = 'w-3.5 h-3.5',
}: {
  platform: SocialPlatform;
  className?: string;
}) {
  switch (platform) {
    case 'instagram':
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <rect width="20" height="20" x="2" y="2" rx="5" ry="5" />
          <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z" />
          <line x1="17.5" x2="17.51" y1="6.5" y2="6.5" />
        </svg>
      );
    case 'tiktok':
      return (
        <svg className={`${className} fill-current`} viewBox="0 0 24 24">
          <path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-5.2 1.74 2.89 2.89 0 0 1 2.31-4.64 2.93 2.93 0 0 1 .88.13V9.4a6.84 6.84 0 0 0-1-.05A6.33 6.33 0 0 0 5 20.1a6.34 6.34 0 0 0 10.86-4.43v-7a8.16 8.16 0 0 0 4.77 1.52v-3.4a4.85 4.85 0 0 1-1-.1z" />
        </svg>
      );
    case 'youtube':
      return (
        <svg className={`${className} fill-current`} viewBox="0 0 24 24">
          <path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
        </svg>
      );
    case 'x':
      return (
        <svg className={`${className} fill-current`} viewBox="0 0 24 24">
          <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
        </svg>
      );
    case 'linkedin':
      return (
        <svg className={`${className} fill-current`} viewBox="0 0 24 24">
          <path d="M19 3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14m-.5 15.5v-5.3a3.26 3.26 0 0 0-3.26-3.26c-.85 0-1.84.52-2.28 1.3v-1.11h-2.79v8.37h2.79v-4.93c0-.77.62-1.4 1.39-1.4a1.4 1.4 0 0 1 1.4 1.4v4.93h2.75M6.88 8.56a1.68 1.68 0 0 0 1.68-1.68c0-.93-.75-1.69-1.68-1.69a1.69 1.69 0 0 0-1.69 1.69c0 .93.76 1.68 1.69 1.68m1.39 9.94v-8.37H5.5v8.37h2.77z" />
        </svg>
      );
  }
}

const PLATFORM_STYLES: Record<SocialPlatform, { badge: string; button: string }> = {
  instagram: {
    badge: 'bg-pink-50 text-pink-700 border-pink-200 hover:bg-pink-100',
    button: 'bg-gradient-to-r from-pink-600 to-rose-500 hover:from-pink-500 hover:to-rose-400 text-white',
  },
  tiktok: {
    badge: 'bg-neutral-900 text-white border-neutral-800 hover:bg-neutral-800',
    button: 'bg-neutral-950 hover:bg-neutral-800 text-white',
  },
  youtube: {
    badge: 'bg-red-50 text-red-700 border-red-200 hover:bg-red-100',
    button: 'bg-red-600 hover:bg-red-500 text-white',
  },
  x: {
    badge: 'bg-neutral-100 text-neutral-900 border-neutral-300 hover:bg-neutral-200',
    button: 'bg-black hover:bg-neutral-800 text-white',
  },
  linkedin: {
    badge: 'bg-blue-50 text-blue-700 border-blue-200 hover:bg-blue-100',
    button: 'bg-blue-700 hover:bg-blue-600 text-white',
  },
};

export function SocialPostBadges({
  article,
  variant = 'admin',
}: {
  article: Pick<Article, 'social_posts'>;
  variant?: 'admin' | 'article' | 'compact';
}) {
  if (variant === 'admin') {
    const entries = getAllSocialEntries(article);
    if (entries.length === 0) {
      return <span className="text-xs text-neutral-300">—</span>;
    }

    return (
      <div className="flex flex-wrap gap-1.5">
        {entries.map((entry) => {
          const style = PLATFORM_STYLES[entry.platform].badge;
          if (entry.url) {
            return (
              <a
                key={entry.platform}
                href={entry.url}
                target="_blank"
                rel="noopener noreferrer"
                title={`Abrir post no ${entry.name}: ${entry.url}`}
                className={`inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full border transition-colors whitespace-nowrap ${style}`}
              >
                <SocialPlatformIcon platform={entry.platform} className="w-3 h-3 shrink-0" />
                <span>{entry.shortName}</span>
                <ArrowUpRight className="w-3 h-3 opacity-70 shrink-0" />
              </a>
            );
          }

          return (
            <span
              key={entry.platform}
              title={`Enviado para a Inbox/Rascunho do ${entry.name} (edite a matéria para colar o link público)`}
              className="inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full border bg-amber-50 text-amber-800 border-amber-200 whitespace-nowrap"
            >
              <SocialPlatformIcon platform={entry.platform} className="w-3 h-3 shrink-0" />
              <span>{entry.shortName}</span>
              <Clock className="w-2.5 h-2.5 text-amber-600 shrink-0" />
            </span>
          );
        })}
      </div>
    );
  }

  const published = getPublishedSocialLinks(article);
  if (published.length === 0) {
    return null;
  }

  if (variant === 'compact') {
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        {published.map((item) => (
          <a
            key={item.platform}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            title={`Ver no ${item.name}`}
            className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full border transition-colors ${PLATFORM_STYLES[item.platform].badge}`}
          >
            <SocialPlatformIcon platform={item.platform} className="w-2.5 h-2.5 shrink-0" />
            <span>{item.shortName}</span>
            <ArrowUpRight className="w-2.5 h-2.5 opacity-75 shrink-0" />
          </a>
        ))}
      </div>
    );
  }

  // variant === 'article'
  return (
    <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-4 sm:p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-[11px] font-black uppercase tracking-wider text-emerald-700 block">
            Também nas Redes Sociais
          </span>
          <p className="text-xs text-neutral-600 mt-0.5">
            Esta notícia também foi publicada em formato curto nos nossos canais oficiais:
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {published.map((item) => (
          <a
            key={item.platform}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            className={`inline-flex items-center gap-1.5 text-xs font-extrabold px-3.5 py-2 rounded-lg transition-all shadow-sm ${PLATFORM_STYLES[item.platform].button}`}
          >
            <SocialPlatformIcon platform={item.platform} className="w-3.5 h-3.5 shrink-0" />
            <span>Ver no {item.name}</span>
            <ArrowUpRight className="w-3.5 h-3.5 opacity-80 shrink-0" />
          </a>
        ))}
      </div>
    </div>
  );
}
