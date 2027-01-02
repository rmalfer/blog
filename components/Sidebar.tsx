import React from 'react';
import Link from 'next/link';
import { Article } from '@/lib/types';
import { AdSenseSlot } from './AdSenseSlot';
import { TrendingUp, Tag, ExternalLink, Headphones } from 'lucide-react';

interface SidebarProps {
  trendingArticles?: Article[];
}

const CURATED_TOPICS = [
  'Inteligência Artificial',
  'Robôs Humanoides',
  'Saúde & Biotec',
  'Exploração Espacial',
  'Ollama',
  'Agentes',
  'Startups',
  'SpaceX',
  'Automação',
];

export function Sidebar({ trendingArticles = [] }: SidebarProps) {
  const trending = trendingArticles.slice(0, 5);

  return (
    <aside className="space-y-10">
      {/* Mais Lidas (Ranked 1 - 5) */}
      <div className="border-t-2 border-black pt-4">
        <div className="flex items-center gap-2 mb-6">
          <TrendingUp className="w-5 h-5 text-emerald-500" />
          <h3 className="text-sm font-black uppercase tracking-wider text-black">
            Mais Lidas da Semana
          </h3>
        </div>

        <div className="space-y-5">
          {trending.map((item, idx) => (
            <div key={item.id || item.slug} className="flex items-start gap-4 group">
              <span className="text-3xl font-black text-neutral-300 group-hover:text-emerald-500 transition-colors shrink-0 font-sans leading-none w-6">
                {idx + 1}
              </span>
              <div className="space-y-1">
                <span className="text-[10px] font-black uppercase tracking-wider text-emerald-600">
                  {item.category_name}
                </span>
                <Link href={`/noticia/${item.slug}`} className="block">
                  <h4 className="text-sm font-bold text-black group-hover:text-emerald-600 transition-colors leading-snug line-clamp-2">
                    {item.title}
                  </h4>
                </Link>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Anúncio AdSense Médio 300x250 */}
      <AdSenseSlot slotId="300x250_sidebar" format="rectangle" label="PUBLICIDADE" />

      {/* Card Podcast Oficial (abre direto no app Apple Podcasts no iPhone) */}
      <div className="bg-neutral-950 text-white border border-neutral-800 border-l-4 border-l-emerald-500 rounded-xl p-5 space-y-3 shadow-sm">
        <div className="flex items-center gap-3">
          <img
            src="/images/podcast/show-cover-3000.jpg"
            alt="Podcast Um Futuro Próximo"
            width={56}
            height={56}
            className="w-14 h-14 rounded-lg object-cover border border-neutral-700 shrink-0"
          />
          <div>
            <span className="text-[10px] font-black uppercase tracking-widest text-emerald-400 block">
              Podcast Oficial
            </span>
            <Link href="/podcast" className="text-sm font-black text-white hover:text-emerald-400 transition-colors">
              Um Futuro Próximo
            </Link>
          </div>
        </div>
        <p className="text-xs text-neutral-300 leading-relaxed">
          Ouça os giros de notícias e dossiês de IA e Robótica na voz de Riccardo Malfer direto no seu celular.
        </p>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <a
            href="https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-[11px] font-extrabold bg-purple-600 hover:bg-purple-500 text-white px-3 py-1.5 rounded-lg transition-colors"
          >
            <Headphones className="w-3.5 h-3.5" />
            <span>Apple</span>
          </a>
          <a
            href="https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-[11px] font-extrabold bg-[#1DB954] hover:opacity-90 text-black px-3 py-1.5 rounded-lg transition-colors"
          >
            <Headphones className="w-3.5 h-3.5" />
            <span>Spotify</span>
          </a>
          <Link
            href="/podcast"
            className="inline-flex items-center gap-1 text-[11px] font-bold bg-neutral-800 hover:bg-neutral-700 text-emerald-400 px-3 py-1.5 rounded-lg transition-colors"
          >
            <span>Episódios</span>
          </Link>
        </div>
      </div>

      {/* Card Autor: Riccardo Malfer */}
      <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-5 space-y-3">
        <div className="flex items-center gap-3">
          <img
            src="/images/author/riccardo-malfer.webp"
            alt="Riccardo Malfer"
            width={56}
            height={56}
            className="w-14 h-14 rounded-full object-cover border-2 border-emerald-500 shrink-0"
          />
          <div>
            <Link href="/sobre" className="text-sm font-black text-black hover:text-emerald-600 transition-colors">
              Riccardo Malfer
            </Link>
            <p className="text-xs text-neutral-500">Editor & Especialista em IA</p>
          </div>
        </div>
        <p className="text-xs text-neutral-600 leading-relaxed">
          Especialista em arquitetura de IA generativa, modelos locais, robótica corporificada e engenharia de software aplicada. Fundador do portal Um Futuro Próximo.
        </p>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Link
            href="/sobre"
            className="text-[11px] font-bold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 px-2.5 py-1 rounded border border-emerald-200 transition-colors"
          >
            Perfil Editorial
          </Link>
          <a
            href="https://www.linkedin.com/in/malfer/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-[11px] font-bold text-neutral-700 bg-white hover:bg-neutral-100 px-2.5 py-1 rounded border border-neutral-200 transition-colors"
          >
            <span>LinkedIn</span>
            <ExternalLink className="w-2.5 h-2.5" />
          </a>
          <a
            href="https://twitter.com/rmalfer"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-[11px] font-bold text-neutral-700 bg-white hover:bg-neutral-100 px-2.5 py-1 rounded border border-neutral-200 transition-colors"
          >
            <span>X</span>
            <ExternalLink className="w-2.5 h-2.5" />
          </a>
        </div>
        <div className="pt-2 border-t border-neutral-200 flex items-center justify-between text-xs font-semibold text-neutral-600">
          <span className="text-emerald-700">Publicação Independente</span>
          <span>São Paulo, BR</span>
        </div>
      </div>

      {/* Tópicos do Futuro */}
      <div>
        <div className="flex items-center gap-2 mb-4">
          <Tag className="w-4 h-4 text-emerald-600" />
          <h4 className="text-xs font-black uppercase tracking-wider text-black">
            Tópicos em Destaque
          </h4>
        </div>

        <div className="flex flex-wrap gap-2">
          {CURATED_TOPICS.map((topic) => (
            <Link
              key={topic}
              href={`/?q=${encodeURIComponent(topic)}`}
              rel="nofollow"
              className="text-xs font-medium px-3 py-1.5 rounded-full bg-neutral-100 text-neutral-700 hover:bg-black hover:text-white transition-colors"
            >
              #{topic}
            </Link>
          ))}
        </div>
      </div>

      {/* Anúncio AdSense Sidebar Inferior (Abaixo de Tópicos) */}
      <AdSenseSlot slotId="sidebar_bottom" format="rectangle" label="PUBLICIDADE" />
    </aside>
  );
}
