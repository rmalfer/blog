import React from 'react';
import { Metadata } from 'next';
import Link from 'next/link';
import { SITE_URL } from '@/lib/utils';
import { BookOpen, ExternalLink, Mail } from 'lucide-react';

export const metadata: Metadata = {
  title: 'Sobre Nós e Expediente Editorial',
  description:
    'Conheça a missão editorial, a metodologia técnica, os critérios de transparência e o fundador Riccardo Malfer do portal Um Futuro Próximo.',
  alternates: {
    canonical: `${SITE_URL}/sobre`,
  },
};

export default function SobrePage() {
  return (
    <div className="max-w-4xl mx-auto space-y-10 py-4">
      {/* Header */}
      <div className="bg-neutral-950 text-white rounded-2xl p-8 sm:p-10 border-b-4 border-emerald-500">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-3">
          <BookOpen className="w-3.5 h-3.5" />
          <span>Quem Somos & Expediente</span>
        </div>
        <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-white">
          Sobre o Portal Um Futuro Próximo
        </h1>
        <p className="text-neutral-400 text-base sm:text-lg mt-3 max-w-2xl">
          Publicação independente dedicada a guias técnicos aprofundados, engenharia de Inteligência Artificial, robótica corporificada e análise prática de tecnologias emergentes.
        </p>
      </div>

      {/* Main Content */}
      <div className="article-body bg-white border border-neutral-200 rounded-2xl p-6 sm:p-10 space-y-6">
        <h2>Nossa Missão Editorial</h2>
        <p>
          O <strong>Um Futuro Próximo</strong> (<a href="https://umfuturoproximo.com.br">umfuturoproximo.com.br</a>) é uma publicação digital independente em língua portuguesa criada para preencher a lacuna entre comunicados de marketing superficial e artigos acadêmicos inacessíveis. Nosso foco está na engenharia real, nos custos operacionais, nos limites técnicos e no impacto prático das tecnologias emergentes no Brasil e no mundo.
        </p>
        <p>
          Nossos guias, comparativos e ensaios cobrem cinco grandes frentes tecnológicas, além da curadoria de dossiês na <Link href="/categoria/especial">Área Especial</Link>:
        </p>
        <ul>
          <li>
            <strong><Link href="/categoria/inteligencia-artificial">Inteligência Artificial</Link>:</strong> Engenharia de modelos de linguagem (LLMs), quantização e execução local (Ollama, llama.cpp e GGUF), arquiteturas RAG, avaliação de sistemas em produção (Evals), segurança de agentes e protocolos como MCP.
          </li>
          <li>
            <strong><Link href="/categoria/robos-humanoides">Robôs Humanoides</Link>:</strong> Inteligência Artificial Corporificada (<em>Embodied AI</em>), modelos Visão-Linguagem-Ação (VLA), atuadores elétricos, sensores táteis, simulação física, segurança industrial (ISO 10218 / NR-12) e retorno econômico em fábricas e logística.
          </li>
          <li>
            <strong><Link href="/categoria/saude-biotec">Saúde & Biotecnologia</Link>:</strong> Cobertura estritamente voltada à <em>engenharia computacional, bioinformática, qualidade de software médico e governança de dados sob a LGPD</em> — sempre com caráter informativo e educacional, sem substituir orientação médica profissional.
          </li>
          <li>
            <strong><Link href="/categoria/exploracao-espacial">Exploração Espacial</Link>:</strong> Lançamentos orbitais, foguetes reutilizáveis, constelações de satélites, propulsão aeroespacial, missões lunares e marcianas, além da economia da órbita terrestre baixa.
          </li>
          <li>
            <strong><Link href="/categoria/startups-futuro">Startups & Futuro</Link>:</strong> Unit economics de produtos de IA, infraestrutura de data centers e matriz energética brasileira, soberania de dados, arquitetura de software em escala e governança corporativa.
          </li>
        </ul>

        <h2>Sobre o Fundador e Editor-Chefe</h2>
        <div className="bg-neutral-950 text-white rounded-2xl p-6 sm:p-8 my-6 border-l-4 border-emerald-500 flex flex-col sm:flex-row gap-6 items-start sm:items-center">
          <img
            src="/images/author/riccardo-malfer.webp"
            alt="Riccardo Malfer — Fundador e Editor-Chefe do portal Um Futuro Próximo"
            width={96}
            height={96}
            className="w-24 h-24 rounded-full object-cover border-2 border-emerald-500 shrink-0 shadow-md m-0"
          />
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <h3 className="text-xl font-black text-white m-0">Riccardo Malfer</h3>
              <span className="text-xs bg-neutral-800 text-emerald-400 px-2.5 py-1 rounded font-bold uppercase">
                Fundador & Editor-Chefe
              </span>
            </div>
            <p className="text-sm text-neutral-300 leading-relaxed m-0">
              Profissional de tecnologia e especialista em Inteligência Artificial aplicada, automação, arquiteturas cognitivas e robótica humanoide, atuando em São Paulo (SP). Conduz a pesquisa técnica, testes práticos de modelos locais e a edição independente dos guias e análises publicadas no portal <strong>Um Futuro Próximo</strong>.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <a
                href="https://www.linkedin.com/in/malfer/"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-black bg-emerald-500 hover:bg-emerald-400 px-3 py-1.5 rounded-lg no-underline transition-colors"
              >
                <span>LinkedIn Oficial</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <a
                href="https://twitter.com/rmalfer"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-white bg-neutral-800 hover:bg-neutral-700 px-3 py-1.5 rounded-lg no-underline transition-colors"
              >
                <span>Perfil no X</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <a
                href="mailto:rmalfer@gmail.com"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-400 bg-neutral-900 hover:bg-neutral-800 border border-neutral-700 px-3 py-1.5 rounded-lg no-underline transition-colors"
              >
                <Mail className="w-3.5 h-3.5" />
                <span>rmalfer@gmail.com</span>
              </a>
            </div>
          </div>
        </div>

        <h2>Princípios Editoriais e Metodologia</h2>
        <p>
          Todo o acervo publicado no portal segue diretrizes claras de profundidade, rigor técnico e transparência com o leitor:
        </p>
        <ul>
          <li>
            <strong>Conteúdo Aprofundado e Utilidade Prática:</strong> Priorizamos guias de referência, comparativos arquiteturais, tabelas técnicas, exemplos de configuração e frameworks de decisão voltados a profissionais, engenheiros, gestores e leitores que buscam compreender como a tecnologia realmente opera.
          </li>
          <li>
            <strong>Revisão Técnica e Ceticismo Saudável:</strong> Evitamos sensacionalismo e promessas irreais. Sempre destacamos limitações práticas, custos ocultos, gargalos de hardware, riscos de segurança e requisitos regulatórios aplicáveis ao Brasil (como LGPD e normas industriais).
          </li>
          <li>
            <strong>Independência Editorial e Publicidade:</strong> O portal é mantido de forma independente, com sustentabilidade financeira prevista via publicidade programática (Google AdSense) claramente separada do texto editorial. Anunciantes não influenciam pautas, avaliações ou recomendações técnicas.
          </li>
          <li>
            <strong>Política de Atualização e Correções:</strong> Tecnologias de IA e robótica evoluem rapidamente. Revisamos periodicamente nossos guias perenes e corrigimos prontamente qualquer imprecisão técnica reportada pela comunidade através do e-mail da redação.
          </li>
        </ul>

        <h2>Expediente e Informações Institucionais</h2>
        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-6 text-sm space-y-2">
          <p className="m-0"><strong>Nome do Portal:</strong> Um Futuro Próximo</p>
          <p className="m-0"><strong>Domínio Oficial:</strong> <a href="https://umfuturoproximo.com.br">https://umfuturoproximo.com.br</a></p>
          <p className="m-0"><strong>Direção Editorial e Autoria:</strong> Riccardo Malfer</p>
          <p className="m-0"><strong>Sede Editorial:</strong> São Paulo — SP, Brasil</p>
          <p className="m-0"><strong>E-mail da Redação:</strong> <a href="mailto:rmalfer@gmail.com">rmalfer@gmail.com</a></p>
          <p className="m-0"><strong>Canal de Atendimento:</strong> <Link href="/contato">Página de Contato</Link></p>
        </div>
      </div>
    </div>
  );
}
