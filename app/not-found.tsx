import React from 'react';
import Link from 'next/link';
import { Metadata } from 'next';
import { ArrowLeft, Bot, Cpu, HeartPulse, Rocket, Sparkles, TrendingUp } from 'lucide-react';

export const metadata: Metadata = {
  title: 'Página não encontrada',
  robots: {
    index: false,
    follow: true,
  },
};

export default function NotFound() {
  return (
    <div className="max-w-3xl mx-auto py-12 px-4">
      <div className="bg-white border border-neutral-200 border-t-4 border-t-emerald-500 rounded-2xl p-8 sm:p-10 shadow-sm space-y-6">
        <div className="inline-flex items-center gap-2 bg-black text-emerald-400 text-xs font-black uppercase tracking-wider px-3 py-1 rounded">
          <span>Erro 404</span>
        </div>

        <div className="space-y-2">
          <h1 className="text-3xl sm:text-4xl font-black text-black tracking-tight">
            Página não encontrada
          </h1>
          <p className="text-neutral-600 text-sm sm:text-base leading-relaxed">
            O endereço que você tentou acessar não existe ou foi removido do acervo editorial do{' '}
            <strong>Um Futuro Próximo</strong>. Utilize os atalhos abaixo para continuar navegando:
          </p>
        </div>

        <div className="pt-2">
          <Link
            href="/"
            className="inline-flex items-center gap-2 bg-black hover:bg-emerald-600 text-white text-xs font-extrabold uppercase tracking-wider px-5 py-3 rounded-lg transition-colors"
          >
            <ArrowLeft className="w-4 h-4 text-emerald-400" />
            <span>Voltar para a Página Inicial</span>
          </Link>
        </div>

        <div className="pt-6 border-t border-neutral-200">
          <p className="text-xs font-bold uppercase tracking-wider text-neutral-500 mb-3">
            Explore nossas editorias ativas
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Link
              href="/categoria/inteligencia-artificial"
              className="flex items-center gap-2.5 p-3 rounded-xl bg-neutral-50 hover:bg-emerald-50 border border-neutral-200 hover:border-emerald-300 text-sm font-bold text-neutral-900 transition-colors"
            >
              <Bot className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Inteligência Artificial</span>
            </Link>
            <Link
              href="/categoria/robos-humanoides"
              className="flex items-center gap-2.5 p-3 rounded-xl bg-neutral-50 hover:bg-emerald-50 border border-neutral-200 hover:border-emerald-300 text-sm font-bold text-neutral-900 transition-colors"
            >
              <Cpu className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Robôs Humanoides</span>
            </Link>
            <Link
              href="/categoria/saude-biotec"
              className="flex items-center gap-2.5 p-3 rounded-xl bg-neutral-50 hover:bg-emerald-50 border border-neutral-200 hover:border-emerald-300 text-sm font-bold text-neutral-900 transition-colors"
            >
              <HeartPulse className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Saúde & Biotec</span>
            </Link>
            <Link
              href="/categoria/exploracao-espacial"
              className="flex items-center gap-2.5 p-3 rounded-xl bg-neutral-50 hover:bg-emerald-50 border border-neutral-200 hover:border-emerald-300 text-sm font-bold text-neutral-900 transition-colors"
            >
              <Rocket className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Exploração Espacial</span>
            </Link>
            <Link
              href="/categoria/startups-futuro"
              className="flex items-center gap-2.5 p-3 rounded-xl bg-neutral-50 hover:bg-emerald-50 border border-neutral-200 hover:border-emerald-300 text-sm font-bold text-neutral-900 transition-colors"
            >
              <TrendingUp className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Startups & Futuro</span>
            </Link>
            <Link
              href="/categoria/especial"
              className="sm:col-span-2 flex items-center gap-2.5 p-3 rounded-xl bg-neutral-950 hover:bg-neutral-800 text-sm font-bold text-emerald-400 transition-colors"
            >
              <Sparkles className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Área Especial — Guias Técnicos & Análises</span>
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
