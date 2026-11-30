import React from 'react';
import { Play, ExternalLink } from 'lucide-react';
import { getYouTubeEmbedUrl, getYouTubeWatchUrl } from '@/lib/article-meta';

interface YouTubeEmbedProps {
  url: string | null | undefined;
  title?: string;
}

export function YouTubeEmbed({ url, title = 'Vídeo do YouTube' }: YouTubeEmbedProps) {
  const embedUrl = getYouTubeEmbedUrl(url);
  const watchUrl = getYouTubeWatchUrl(url);

  if (!embedUrl) return null;

  return (
    <figure className="my-6 overflow-hidden rounded-xl border border-neutral-200 bg-neutral-950 shadow-md">
      <div className="flex items-center justify-between gap-3 px-4 py-2.5 bg-neutral-950 border-b border-neutral-800">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-flex items-center justify-center w-6 h-6 rounded bg-red-600 text-white shrink-0">
            <Play className="w-3.5 h-3.5 fill-current ml-0.5" />
          </span>
          <span className="text-xs font-extrabold uppercase tracking-wider text-white truncate">
            Vídeo no YouTube
          </span>
        </div>
        {watchUrl && (
          <a
            href={watchUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-400 hover:text-emerald-300 transition-colors shrink-0"
          >
            <span>Abrir no YouTube</span>
            <ExternalLink className="w-3 h-3" />
          </a>
        )}
      </div>

      <div className="relative aspect-video w-full bg-black">
        <iframe
          src={embedUrl}
          title={title}
          className="absolute inset-0 w-full h-full border-0"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          referrerPolicy="strict-origin-when-cross-origin"
          allowFullScreen
          loading="lazy"
        />
      </div>
    </figure>
  );
}
