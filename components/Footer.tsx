'use client';

import React from 'react';
import Link from 'next/link';
import { Bot, Mail, Globe, ArrowUpRight, Cpu } from 'lucide-react';
import { SocialPlatformIcon } from './SocialPostBadges';
import { OPEN_COOKIE_SETTINGS_EVENT } from './CookieConsentBanner';
import { SocialPlatform } from '@/lib/types';

const SOCIAL_PROFILES: {
  platform: SocialPlatform;
  label: string;
  href: string;
  handle: string;
}[] = [
  {
    platform: 'instagram',
    label: 'Instagram',
    href: 'https://www.instagram.com/umfuturoproximonews',
    handle: '@umfuturoproximonews',
  },
  {
    platform: 'tiktok',
    label: 'TikTok',
    href: 'https://www.tiktok.com/@umfuturoproximonews',
    handle: '@umfuturoproximonews',
  },
  {
    platform: 'youtube',
    label: 'YouTube',
    href: 'https://www.youtube.com/@umfuturoproximonewsletter',
    handle: '@umfuturoproximonewsletter',
  },
  {
    platform: 'x',
    label: 'X',
    href: 'https://x.com/umfuturoproximo',
    handle: '@umfuturoproximo',
  },
];

export function Footer() {
  return (
    <footer className="bg-black text-neutral-300 pt-16 pb-12 border-t-4 border-emerald-500">
      <div className="max-w-7xl mx-auto px-4 sm:px-8">
        {/* Top Newsletter CTA */}
        <div id="newsletter" className="bg-neutral-900 border border-neutral-800 rounded-xl p-8 mb-16 relative overflow-hidden">
          <div className="absolute right-0 top-0 w-96 h-96 bg-emerald-500/5 rounded-full blur-3xl pointer-events-none"></div>
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center relative z-10">
            <div className="lg:col-span-7">
              <div className="inline-flex items-center gap-2 text-emerald-400 text-xs font-bold uppercase tracking-wider mb-2">
                <Cpu className="w-4 h-4" />
                <span>Redação & Sugestões de Pauta</span>
              </div>
              <h3 className="text-2xl sm:text-3xl font-black text-white tracking-tight">
                Envie pautas, pesquisas ou fale diretamente com o editor
              </h3>
              <p className="text-neutral-400 text-sm mt-2 max-w-xl">
                Cobertura independente sobre Inteligência Artificial, robótica humanoide, biotecnologia, exploração espacial e inovação. Contato direto pelo e-mail rmalfer@gmail.com.
              </p>
            </div>
            <div className="lg:col-span-5 flex flex-col sm:flex-row lg:justify-end gap-3">
              <a
                href="mailto:rmalfer@gmail.com?subject=Boletim%20e%20Pautas%20—%20Um%20Futuro%20Pr%C3%B3ximo"
                className="inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-black font-extrabold text-xs uppercase tracking-wider px-6 py-3.5 rounded-lg transition-all whitespace-nowrap"
              >
                <Mail className="w-4 h-4" />
                <span>Falar com a Redação</span>
              </a>
              <Link
                href="/contato"
                className="inline-flex items-center justify-center gap-2 bg-neutral-800 hover:bg-neutral-700 text-white font-bold text-xs uppercase tracking-wider px-5 py-3.5 rounded-lg transition-all whitespace-nowrap"
              >
                <span>Página de Contato</span>
                <ArrowUpRight className="w-4 h-4 text-emerald-400" />
              </Link>
            </div>
          </div>
        </div>

        {/* Multi-column Grid */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-10 pb-12 border-b border-neutral-800">
          {/* Col 1: Brand & Author */}
          <div className="md:col-span-5 space-y-4">
            <Link href="/" className="inline-flex items-center gap-3 group">
              <img
                src="/images/brand/logo.png"
                alt="Logo Um Futuro Próximo"
                width={40}
                height={40}
                className="w-10 h-10 shrink-0 rounded-lg object-cover ring-1 ring-white/15 group-hover:scale-105 transition-transform"
              />
              <span className="text-2xl font-black tracking-tight text-white uppercase">
                Um Futuro<span className="text-emerald-500">.</span>Próximo
              </span>
            </Link>
            <p className="text-sm text-neutral-400 leading-relaxed max-w-sm">
              Portal independente de jornalismo e análise tecnológica de ponta. Focado na fronteira da Inteligência Artificial, robótica corporificada, saúde preditiva, exploração espacial e inovação.
            </p>
            <div className="pt-2 text-xs text-neutral-400">
              <span className="text-white font-semibold block">Autor & Editor-Chefe:</span>
              <span>Riccardo Malfer</span>
            </div>
            <div className="pt-2">
              <span className="text-white font-bold text-xs uppercase tracking-widest block mb-3">
                Siga nas Redes Sociais
              </span>
              <div className="flex items-center gap-2.5">
                {SOCIAL_PROFILES.map((social) => (
                  <a
                    key={social.platform}
                    href={social.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={`${social.label} (${social.handle})`}
                    title={`${social.label}: ${social.handle}`}
                    className="inline-flex items-center justify-center w-10 h-10 rounded-lg bg-neutral-900 border border-neutral-800 text-neutral-300 hover:text-emerald-400 hover:border-emerald-500/50 hover:bg-neutral-800 transition-all"
                  >
                    <SocialPlatformIcon platform={social.platform} className="w-4 h-4" />
                  </a>
                ))}
              </div>
            </div>
          </div>

          {/* Col 2: Categorias */}
          <div className="md:col-span-3">
            <h4 className="text-white font-bold text-xs uppercase tracking-widest mb-4">
              Categorias Principais
            </h4>
            <ul className="space-y-2.5 text-sm">
              <li>
                <Link href="/categoria/inteligencia-artificial" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Inteligência Artificial</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/categoria/robos-humanoides" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Robôs Humanoides</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/categoria/saude-biotec" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Saúde & Biotec</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/categoria/exploracao-espacial" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Exploração Espacial</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/categoria/startups-futuro" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Startups & Futuro</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/categoria/especial" className="text-emerald-400 hover:text-emerald-300 font-semibold transition-colors flex items-center justify-between">
                  <span>Especial</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-emerald-500" />
                </Link>
              </li>
            </ul>
          </div>

          {/* Col 3: Navegação & Legal */}
          <div className="md:col-span-4">
            <h4 className="text-white font-bold text-xs uppercase tracking-widest mb-4">
              Portal & Transparência
            </h4>
            <ul className="space-y-2.5 text-sm">
              <li>
                <Link href="/sobre" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Sobre Nós & Expediente Editorial</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/contato" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Contato & Redação</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/privacidade" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Política de Privacidade e Cookies (LGPD)</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/termos" className="text-neutral-400 hover:text-emerald-400 transition-colors flex items-center justify-between">
                  <span>Termos e Condições de Uso</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
              <li>
                <Link href="/podcast" className="text-emerald-400 hover:text-emerald-300 font-semibold transition-colors flex items-center justify-between">
                  <span>Podcast & Feeds RSS (Apple / Spotify)</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-emerald-500" />
                </Link>
              </li>
              <li>
                <a
                  href="https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-purple-300 hover:text-purple-200 font-semibold transition-colors flex items-center justify-between"
                >
                  <span>Ouvir no Apple Podcasts</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-purple-400" />
                </a>
              </li>
              <li>
                <a
                  href="https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[#1DB954] hover:text-emerald-300 font-semibold transition-colors flex items-center justify-between"
                >
                  <span>Ouvir no Spotify</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-[#1DB954]" />
                </a>
              </li>
              <li>
                <Link href="/links" className="text-neutral-300 hover:text-emerald-300 font-semibold transition-colors flex items-center justify-between">
                  <span>Redes Sociais (@umfuturoproximonews)</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-emerald-500" />
                </Link>
              </li>
              <li>
                <Link href="/sitemap.xml" className="text-neutral-400 hover:text-white transition-colors flex items-center justify-between">
                  <span>Mapa do Site (XML Sitemap)</span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-neutral-600" />
                </Link>
              </li>
            </ul>
          </div>
        </div>

        {/* Bottom bar */}
        <div className="pt-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-neutral-500">
          <div>
            &copy; {new Date().getFullYear()} Um Futuro Próximo. Todos os direitos reservados. Riccardo Malfer.
          </div>
          <div className="flex flex-wrap items-center gap-6">
            <button
              type="button"
              onClick={() => window.dispatchEvent(new Event(OPEN_COOKIE_SETTINGS_EVENT))}
              className="text-neutral-400 hover:text-emerald-400 underline underline-offset-4 transition-colors cursor-pointer"
            >
              Preferências de Cookies
            </button>
            <span>Brasil • São Paulo (BR-SP)</span>
            <span>Versão 2.0</span>
          </div>
        </div>
      </div>
    </footer>
  );
}
