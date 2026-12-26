'use client';

import React from 'react';
import { SocialPlatform, SocialPostsMap } from '@/lib/types';
import { SOCIAL_PLATFORMS, isValidHttpUrl } from '@/lib/article-meta';
import { SocialPlatformIcon } from '@/components/SocialPostBadges';
import { ExternalLink, Share2, Clock, X } from 'lucide-react';

interface SocialPostsEditorProps {
  value: SocialPostsMap;
  onChange: (next: SocialPostsMap) => void;
}

export function SocialPostsEditor({ value, onChange }: SocialPostsEditorProps) {
  const handleUrlChange = (platform: SocialPlatform, rawUrl: string) => {
    const trimmed = rawUrl.trim();
    const next: SocialPostsMap = { ...value };

    if (!trimmed) {
      delete next[platform];
    } else {
      next[platform] = {
        ...next[platform],
        url: rawUrl,
        status: 'published',
        published_at: next[platform]?.published_at || new Date().toISOString(),
      };
    }

    onChange(next);
  };

  const handleClearPlatform = (platform: SocialPlatform) => {
    const next: SocialPostsMap = { ...value };
    delete next[platform];
    onChange(next);
  };

  return (
    <div className="space-y-3 p-4 bg-neutral-50 border border-neutral-200 rounded-xl">
      <div className="flex items-center justify-between gap-2">
        <div>
          <label className="text-xs font-black uppercase tracking-wider text-neutral-700 flex items-center gap-1.5">
            <Share2 className="w-3.5 h-3.5 text-emerald-600" />
            <span>Publicação nas Redes Sociais (Links Oficiais)</span>
          </label>
          <p className="text-[11px] text-neutral-500 mt-0.5">
            Cole o link do post em cada rede onde esta notícia foi publicada. O robô preenche Instagram, TikTok, YouTube Shorts e X automaticamente.
          </p>
        </div>
      </div>

      <div className="space-y-2.5 pt-1">
        {SOCIAL_PLATFORMS.map((platform) => {
          const entry = value[platform.id];
          const urlVal = entry?.url || '';
          const isInboxOnly = entry?.status === 'inbox' && !urlVal.trim();
          const hasInvalidUrl = Boolean(urlVal.trim()) && !isValidHttpUrl(urlVal);
          const hasValidUrl = isValidHttpUrl(urlVal);

          return (
            <div
              key={platform.id}
              className="bg-white border border-neutral-200 rounded-lg p-3 space-y-1.5"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center justify-center w-6 h-6 rounded-md bg-neutral-100 text-neutral-800">
                    <SocialPlatformIcon platform={platform.id} className="w-3.5 h-3.5" />
                  </span>
                  <span className="text-xs font-extrabold text-neutral-800">{platform.name}</span>
                  {hasValidUrl && (
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                      Publicado
                    </span>
                  )}
                  {isInboxOnly && (
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                      <Clock className="w-2.5 h-2.5" />
                      Na Inbox (cole o link público)
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  {hasValidUrl && (
                    <a
                      href={urlVal.trim()}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 hover:text-emerald-900 px-2 py-1 rounded bg-emerald-50 hover:bg-emerald-100 transition-colors"
                    >
                      <span>Abrir</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                  {(urlVal || isInboxOnly) && (
                    <button
                      type="button"
                      onClick={() => handleClearPlatform(platform.id)}
                      title={`Remover marcação de ${platform.name}`}
                      className="p-1 text-neutral-400 hover:text-red-600 rounded transition-colors"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>

              <input
                type="url"
                value={urlVal}
                onChange={(e) => handleUrlChange(platform.id, e.target.value)}
                placeholder={platform.placeholder}
                className="w-full px-3 py-1.5 bg-neutral-50 border border-neutral-300 rounded-md text-xs focus:outline-none focus:border-emerald-500 focus:bg-white"
              />

              {hasInvalidUrl && (
                <p className="text-[11px] font-semibold text-amber-700">
                  Informe uma URL completa começando com https://
                </p>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
