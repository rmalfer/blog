import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { SITE_URL } from '@/lib/utils';
import { Shield } from 'lucide-react';

export const metadata: Metadata = {
  title: {
    absolute:
      'Política de Privacidade — AfiliadosAnalytics / Divulgação Produtos Brasil',
  },
  description:
    'Política de Privacidade da ferramenta AfiliadosAnalytics / Divulgação Produtos Brasil em conformidade com a LGPD (Lei nº 13.709/2018).',
  alternates: {
    canonical: `${SITE_URL}/divulgacaoprodutosbrasil/privacidade`,
  },
};

export default function DivulgacaoProdutosBrasilPrivacidadePage() {
  return (
    <div className="max-w-4xl mx-auto space-y-10 py-4">
      {/* Header */}
      <div className="bg-neutral-950 text-white rounded-2xl p-8 sm:p-10 border-b-4 border-emerald-500">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-3">
          <Shield className="w-3.5 h-3.5" />
          <span>Privacidade & LGPD</span>
        </div>
        <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white">
          Política de Privacidade — AfiliadosAnalytics / Divulgação Produtos Brasil
        </h1>
        <p className="text-neutral-400 text-sm sm:text-base mt-3">
          Em conformidade com a Lei Geral de Proteção de Dados Pessoais (LGPD — Lei nº 13.709/2018).
        </p>
        <p className="text-xs text-neutral-500 mt-4">
          Última atualização: 13/12/2026
        </p>
      </div>

      {/* Content */}
      <div className="article-body bg-white border border-neutral-200 rounded-2xl p-6 sm:p-10 space-y-6">
        <p>
          Esta Política de Privacidade descreve como a ferramenta privada <strong>AfiliadosAnalytics</strong>, vinculada aos canais oficiais da <strong>Divulgação Produtos Brasil</strong>, coleta, utiliza, armazena e protege dados obtidos via APIs oficiais, em total conformidade com a <strong>Lei Geral de Proteção de Dados Pessoais (LGPD — Lei nº 13.709/2018)</strong>.
        </p>

        <h2>1. Dados Coletados via Autorização OAuth</h2>
        <p>
          A coleta de dados ocorre <strong>exclusivamente mediante autorização OAuth expressa do próprio titular</strong> das contas oficiais da Divulgação Produtos Brasil, limitada aos seguintes escopos e informações:
        </p>
        <ul>
          <li>
            <strong>TikTok</strong> (<code>user.info.basic</code>,{' '}
            <code>user.info.stats</code>, <code>video.list</code>): dados básicos do perfil e métricas agregadas dos vídeos publicados;
          </li>
          <li>
            <strong>Instagram</strong> (<code>instagram_basic</code>,{' '}
            <code>instagram_manage_insights</code>, <code>pages_show_list</code>,{' '}
            <code>pages_read_engagement</code>): informações da conta profissional vinculada e insights agregados de desempenho;
          </li>
          <li>
            <strong>YouTube Data API</strong>: estatísticas públicas do canal e dos vídeos/Shorts publicados.
          </li>
        </ul>

        <h2>2. Dados que NÃO São Coletados</h2>
        <p>
          O <strong>AfiliadosAnalytics</strong> segue estritamente o princípio da minimização de dados e <strong>NÃO coleta</strong>, em nenhuma hipótese:
        </p>
        <ul>
          <li>Senhas ou credenciais de login das plataformas;</li>
          <li>Mensagens privadas (DMs) ou conversas diretas;</li>
          <li>Dados bancários, cartões ou informações financeiras pessoais;</li>
          <li>Dados pessoais ou individuais de seguidores, espectadores ou comentadores.</li>
        </ul>

        <h2>3. Finalidade e Compartilhamento de Dados</h2>
        <p>
          Todos os dados obtidos são utilizados <strong>exclusivamente para exibição em painel privado local de analytics</strong>, permitindo ao titular acompanhar a performance dos próprios conteúdos.
        </p>
        <ul>
          <li>
            Os dados <strong>nunca são vendidos</strong>;
          </li>
          <li>
            Os dados <strong>nunca são compartilhados com terceiros</strong>;
          </li>
          <li>
            Os dados <strong>nunca são utilizados para treinar modelos de Inteligência Artificial (IA)</strong>.
          </li>
        </ul>

        <h2>4. Armazenamento e Segurança</h2>
        <p>
          Os tokens de acesso OAuth e as credenciais de integração são mantidos em <strong>armazenamento local restrito</strong> (arquivo de ambiente <code>.env</code>), com acesso exclusivo do titular do projeto, sem exposição pública ou envio a servidores de terceiros.
        </p>

        <h2>5. Direitos do Titular, Revogação e Exclusão de Dados</h2>
        <p>
          Em conformidade com a LGPD (Lei nº 13.709/2018), o titular possui direito de revogação imediata do consentimento e exclusão integral dos dados armazenados:
        </p>
        <ul>
          <li>
            <strong>Revogação imediata:</strong> o acesso OAuth pode ser revogado a qualquer momento diretamente nas configurações de aplicativos conectados do TikTok, Instagram/Meta ou Google/YouTube.
          </li>
          <li>
            <strong>Solicitação de exclusão:</strong> solicitações de exclusão ou esclarecimentos sobre dados podem ser enviadas para{' '}
            <a href="mailto:divulgacaoprodutosbrasil@gmail.com">
              divulgacaoprodutosbrasil@gmail.com
            </a>
            , com atendimento e exclusão garantidos em até <strong>5 dias úteis</strong>.
          </li>
        </ul>

        <h2>6. Contato</h2>
        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-5 my-4 text-sm space-y-1">
          <p className="mb-1">
            <strong>Aplicação / Controlador:</strong> AfiliadosAnalytics / Divulgação Produtos Brasil
          </p>
          <p className="mb-1">
            <strong>E-mail para Privacidade e Exclusão de Dados:</strong>{' '}
            <a href="mailto:divulgacaoprodutosbrasil@gmail.com">
              divulgacaoprodutosbrasil@gmail.com
            </a>
          </p>
          <p className="mb-1">
            <strong>Termos de Uso:</strong>{' '}
            <Link href="/divulgacaoprodutosbrasil/termos">
              Termos de Uso — AfiliadosAnalytics / Divulgação Produtos Brasil
            </Link>
          </p>
          <p className="mb-0">
            <strong>Última atualização:</strong> 13/12/2026
          </p>
        </div>
      </div>
    </div>
  );
}
