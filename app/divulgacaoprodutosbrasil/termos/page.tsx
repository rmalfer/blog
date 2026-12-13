import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { SITE_URL } from '@/lib/utils';
import { Scale } from 'lucide-react';

export const metadata: Metadata = {
  title: {
    absolute: 'Termos de Uso — AfiliadosAnalytics / Divulgação Produtos Brasil',
  },
  description:
    'Termos de Uso da ferramenta privada AfiliadosAnalytics, utilizada nos canais oficiais da Divulgação Produtos Brasil para consolidação de métricas via APIs oficiais.',
  alternates: {
    canonical: `${SITE_URL}/divulgacaoprodutosbrasil/termos`,
  },
};

export default function DivulgacaoProdutosBrasilTermosPage() {
  return (
    <div className="max-w-4xl mx-auto space-y-10 py-4">
      {/* Header */}
      <div className="bg-neutral-950 text-white rounded-2xl p-8 sm:p-10 border-b-4 border-emerald-500">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-3">
          <Scale className="w-3.5 h-3.5" />
          <span>Diretrizes Legais</span>
        </div>
        <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white">
          Termos de Uso — AfiliadosAnalytics / Divulgação Produtos Brasil
        </h1>
        <p className="text-neutral-400 text-sm sm:text-base mt-3">
          Condições de utilização da ferramenta interna de analytics dos canais oficiais da Divulgação Produtos Brasil e diretrizes de transparência comercial.
        </p>
        <p className="text-xs text-neutral-500 mt-4">
          Última atualização: 13/12/2026
        </p>
      </div>

      {/* Content */}
      <div className="article-body bg-white border border-neutral-200 rounded-2xl p-6 sm:p-10 space-y-6">
        <p>
          Estes Termos de Uso regulam a utilização da aplicação <strong>AfiliadosAnalytics</strong>, vinculada aos canais oficiais da <strong>Divulgação Produtos Brasil</strong>. Ao autorizar ou utilizar a ferramenta, o titular concorda com as disposições abaixo e com a nossa{' '}
          <Link href="/divulgacaoprodutosbrasil/privacidade">
            Política de Privacidade
          </Link>
          .
        </p>

        <h2>1. Finalidade da Ferramenta</h2>
        <p>
          O <strong>AfiliadosAnalytics</strong> é uma ferramenta privada e de uso estritamente interno, desenvolvida para consolidar métricas de desempenho dos canais oficiais da <strong>Divulgação Produtos Brasil</strong>:
        </p>
        <ul>
          <li>
            <strong>Instagram:</strong> @divulgacaoprodutosbrasil
          </li>
          <li>
            <strong>TikTok:</strong> @divulgacaoprodbrasil
          </li>
          <li>
            <strong>YouTube:</strong> @DivulgacaoProdutosBrasil
          </li>
        </ul>
        <p>
          A ferramenta reúne indicadores agregados — como visualizações (views), curtidas, comentários, compartilhamentos e cliques — exclusivamente por meio das APIs oficiais de cada plataforma: <strong>TikTok Display API</strong>, <strong>Instagram Graph API</strong> e <strong>YouTube Data API</strong>.
        </p>

        <h2>2. Escopo de Uso e Restrições</h2>
        <ul>
          <li>
            <strong>Sem publicação não autorizada:</strong> A aplicação não publica, edita ou exclui conteúdo em nenhuma conta sem a autorização expressa do titular.
          </li>
          <li>
            <strong>Uso privado e não comercializado:</strong> O acesso à ferramenta é exclusivo do titular dos canais oficiais. O <strong>AfiliadosAnalytics</strong> não oferece cadastro público nem comercializa acesso, dados ou serviços para terceiros.
          </li>
        </ul>

        <h2>3. Transparência Comercial e Links de Afiliado</h2>
        <p>
          Os canais oficiais da <strong>Divulgação Produtos Brasil</strong> divulgam produtos e ofertas por meio de links de programas de afiliados (incluindo <strong>Mercado Livre</strong> e <strong>Shopee</strong>).
        </p>
        <ul>
          <li>
            As compras realizadas através desses links podem gerar uma comissão de afiliado para o canal, <strong>sem nenhum custo adicional ao comprador</strong>.
          </li>
          <li>
            Preços, disponibilidade em estoque, condições de pagamento, emissão de nota fiscal, envio, entregas, trocas e garantias são de responsabilidade exclusiva das respectivas lojas oficiais e vendedores parceiros.
          </li>
        </ul>

        <h2>4. Revogação do Acesso OAuth</h2>
        <p>
          O titular das contas conectadas mantém controle integral sobre as permissões concedidas e pode revogar o acesso OAuth do <strong>AfiliadosAnalytics</strong> a qualquer momento, diretamente nas configurações de segurança e aplicativos conectados da respectiva plataforma (TikTok, Instagram/Meta ou Google/YouTube).
        </p>

        <h2>5. Contato e Atualizações</h2>
        <p>
          Estes Termos de Uso podem ser atualizados periodicamente para refletir ajustes técnicos ou requisitos das APIs oficiais. Para dúvidas, suporte ou solicitações relacionadas a estes Termos, entre em contato:
        </p>
        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-5 my-4 text-sm space-y-1">
          <p className="mb-1">
            <strong>Aplicação / Projeto:</strong> AfiliadosAnalytics / Divulgação Produtos Brasil
          </p>
          <p className="mb-1">
            <strong>E-mail de Contato:</strong>{' '}
            <a href="mailto:divulgacaoprodutosbrasil@gmail.com">
              divulgacaoprodutosbrasil@gmail.com
            </a>
          </p>
          <p className="mb-1">
            <strong>Política de Privacidade:</strong>{' '}
            <Link href="/divulgacaoprodutosbrasil/privacidade">
              Política de Privacidade (LGPD)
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
