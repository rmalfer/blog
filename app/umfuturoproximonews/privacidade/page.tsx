import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { SITE_URL } from '@/lib/utils';
import { Shield } from 'lucide-react';

export const metadata: Metadata = {
  title: {
    absolute: 'Política de Privacidade — Publicador Oficial Um Futuro Próximo (@umfuturoproximonews)',
  },
  description:
    'Política de Privacidade (LGPD) aplicável à integração oficial de API do portal Um Futuro Próximo com os perfis @umfuturoproximonews.',
  alternates: {
    canonical: `${SITE_URL}/umfuturoproximonews/privacidade`,
  },
};

export default function UmFuturoProximoNewsPrivacidadePage() {
  return (
    <div className="max-w-4xl mx-auto space-y-10 py-4">
      <div className="bg-neutral-950 text-white rounded-2xl p-8 sm:p-10 border-b-4 border-emerald-500">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-3">
          <Shield className="w-3.5 h-3.5" />
          <span>Conformidade LGPD & APIs Oficiais</span>
        </div>
        <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white">
          Política de Privacidade — Um Futuro Próximo Social Publisher
        </h1>
        <p className="text-neutral-400 text-sm sm:text-base mt-3">
          Transparência sobre armazenamento de credenciais OAuth e tratamento de dados na integração oficial @umfuturoproximonews.
        </p>
      </div>

      <div className="article-body bg-white border border-neutral-200 rounded-2xl p-6 sm:p-10 space-y-6">
        <p>
          Esta Política de Privacidade complementa a <Link href="/privacidade">Política Geral de Privacidade do Portal Um Futuro Próximo</Link> em conformidade com a Lei Geral de Proteção de Dados (Lei nº 13.709/2018 — LGPD).
        </p>

        <h2>1. Dados Tratados pela Integração OAuth</h2>
        <ul>
          <li>A aplicação acessa exclusivamente os identificadores técnicos da própria conta oficial <strong>@umfuturoproximonews</strong> (<code>open_id</code>, <code>ig_user_id</code>, nome de exibição e tokens OAuth de publicação) necessários para publicar vídeos e cards jornalísticos autorizados.</li>
          <li>Nenhum dado pessoal de seguidores, visitantes ou terceiros é coletado, armazenado ou compartilhado com terceiros por esta ferramenta.</li>
        </ul>

        <h2>2. Segurança, Armazenamento e Exclusão</h2>
        <ul>
          <li>Os tokens OAuth são armazenados localmente em ambiente restrito e excluídos do controle de versão público.</li>
          <li>Para revogar tokens ou solicitar exclusão imediata de credenciais armazenadas, basta remover a permissão do aplicativo nas configurações da conta Meta/TikTok ou entrar em contato pelo e-mail <a href="mailto:rmalfer@gmail.com">rmalfer@gmail.com</a>.</li>
        </ul>
      </div>
    </div>
  );
}
