import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { SITE_URL } from '@/lib/utils';
import { Scale } from 'lucide-react';

export const metadata: Metadata = {
  title: {
    absolute: 'Termos de Uso — Publicador Oficial Um Futuro Próximo (@umfuturoproximonews)',
  },
  description:
    'Termos de Uso da integração editorial interna do portal Um Futuro Próximo com os canais oficiais @umfuturoproximonews no Instagram e TikTok.',
  alternates: {
    canonical: `${SITE_URL}/umfuturoproximonews/termos`,
  },
};

export default function UmFuturoProximoNewsTermosPage() {
  return (
    <div className="max-w-4xl mx-auto space-y-10 py-4">
      <div className="bg-neutral-950 text-white rounded-2xl p-8 sm:p-10 border-b-4 border-emerald-500">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-3">
          <Scale className="w-3.5 h-3.5" />
          <span>Diretrizes Legais & Integração de API</span>
        </div>
        <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white">
          Termos de Uso — Um Futuro Próximo Social Publisher
        </h1>
        <p className="text-neutral-400 text-sm sm:text-base mt-3">
          Condições de utilização da ferramenta editorial interna de distribuição de notícias nos perfis oficiais @umfuturoproximonews.
        </p>
      </div>

      <div className="article-body bg-white border border-neutral-200 rounded-2xl p-6 sm:p-10 space-y-6">
        <p>
          Estes Termos de Uso regulam a aplicação interna <strong>Um Futuro Próximo Social Publisher</strong>, operada pelo portal jornalístico{' '}
          <Link href="/">Um Futuro Próximo</Link> sob responsabilidade editorial de <strong>Riccardo Malfer</strong>, em conjunto com nossa{' '}
          <Link href="/umfuturoproximonews/privacidade">Política de Privacidade</Link>.
        </p>

        <h2>1. Finalidade da Aplicação</h2>
        <p>
          A aplicação é de uso estritamente interno da redação do portal <strong>Um Futuro Próximo</strong> para distribuir resumos audiovisuais e cards jornalísticos das reportagens publicadas no portal diretamente nos canais oficiais da marca:
        </p>
        <ul>
          <li><strong>Instagram Oficial:</strong> @umfuturoproximonews</li>
          <li><strong>TikTok Oficial:</strong> @umfuturoproximonews</li>
          <li><strong>Portal Web:</strong> https://umfuturoproximo.com.br</li>
        </ul>

        <h2>2. Uso Exclusivo de APIs Oficiais e Controle Editorial</h2>
        <ul>
          <li>Toda autenticação e envio ocorrem exclusivamente via <strong>Instagram Graph API</strong> (Meta) e <strong>TikTok Content Posting API / Login Kit</strong> com consentimento OAuth 2.0 explícito do titular da conta.</li>
          <li>A ferramenta é privada, não aberta ao cadastro de terceiros e não comercializa dados ou serviços externos.</li>
          <li>O titular pode revogar o acesso OAuth a qualquer momento nas configurações de segurança do Instagram/Meta ou do TikTok.</li>
        </ul>

        <h2>3. Contato</h2>
        <p>
          Dúvidas ou solicitações podem ser encaminhadas para <a href="mailto:rmalfer@gmail.com">rmalfer@gmail.com</a>.
        </p>
      </div>
    </div>
  );
}
