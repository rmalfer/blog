import React from 'react';
import { Metadata } from 'next';
import { getPublishedArticles, getTrendingArticles } from '@/lib/supabase';
import { articleHasCategory, getArticleCategories } from '@/lib/article-meta';
import { formatDate, SITE_URL } from '@/lib/utils';
import { formatLeadSubtitle } from '@/lib/seo';
import { HeroStory } from '@/components/HeroStory';
import { ArticleCard } from '@/components/ArticleCard';
import { Sidebar } from '@/components/Sidebar';
import { AdSenseSlot } from '@/components/AdSenseSlot';
import Link from 'next/link';
import { Bot, Cpu, HeartPulse, Rocket, Sparkles, ArrowRight, Search, X, Play, Clock } from 'lucide-react';

export const revalidate = 60; // Revalida a cada 60 segundos no Vercel

interface HomePageProps {
  searchParams?: Promise<{ q?: string }>;
}

export async function generateMetadata({ searchParams }: HomePageProps): Promise<Metadata> {
  const resolvedParams = searchParams ? await searchParams : {};
  const searchQuery = resolvedParams?.q?.trim() || '';

  if (searchQuery) {
    return {
      title: `Pesquisa: ${searchQuery}`,
      description: `Resultados da pesquisa interna por "${searchQuery}" no portal Um Futuro Próximo.`,
      robots: {
        index: false,
        follow: true,
      },
      alternates: {
        canonical: SITE_URL,
      },
    };
  }

  return {
    alternates: {
      canonical: SITE_URL,
    },
  };
}

export default async function HomePage({ searchParams }: HomePageProps) {
  const resolvedParams = searchParams ? await searchParams : {};
  const searchQuery = resolvedParams?.q?.trim() || '';

  const [dbArticles, trending, especialArticles] = await Promise.all([
    getPublishedArticles({
      limit: searchQuery ? 30 : 30,
      searchQuery: searchQuery || undefined,
    }),
    getTrendingArticles(5),
    searchQuery ? Promise.resolve([]) : getPublishedArticles({ categorySlug: 'especial', limit: 4 }),
  ]);
  const articles = dbArticles;

  const featured = articles.filter((a) => a.is_featured);
  const heroArticles = featured.length >= 4 ? featured.slice(0, 4) : articles.slice(0, 4);
  const heroIds = new Set(heroArticles.map((a) => a.id || a.slug));
  const feedArticles = searchQuery
    ? articles
    : articles.filter((a) => !heroIds.has(a.id || a.slug));

  const latestEspecial = especialArticles[0] || null;
  const moreEspecial = especialArticles.slice(1, 4);

  // Destaques de Robôs Humanoides
  const humanoidArticles = articles.filter(
    (a) => articleHasCategory(a, 'robos-humanoides')
  ).slice(0, 3);

  return (
    <div className="space-y-12">
      {/* Se estiver em modo busca (?q=...), exibe cabeçalho de resultados; caso contrário, Hero */}
      {searchQuery ? (
        <div className="bg-neutral-950 text-white rounded-2xl p-8 border-b-4 border-emerald-500 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded mb-2">
              <Search className="w-3.5 h-3.5" />
              <span>Pesquisa no Portal</span>
            </div>
            <h1 className="text-2xl sm:text-4xl font-black tracking-tight text-white">
              Resultados para &ldquo;{searchQuery}&rdquo;
            </h1>
            <p className="text-neutral-400 text-sm mt-1">
              {articles.length}{' '}
              {articles.length === 1 ? 'reportagem encontrada' : 'reportagens encontradas'} no acervo editorial
            </p>
          </div>
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider bg-neutral-800 hover:bg-neutral-700 text-white px-4 py-2.5 rounded-lg transition-colors self-start sm:self-auto"
          >
            <X className="w-4 h-4 text-emerald-400" />
            <span>Limpar filtro</span>
          </Link>
        </div>
      ) : (
        <HeroStory articles={heroArticles} />
      )}

      {/* Leaderboard AdSense Top Banner */}
      <AdSenseSlot slotId="728x90_top" format="horizontal" label="PUBLICIDADE" />

      {/* Destaque da Área Especial (último artigo por data) */}
      {!searchQuery && latestEspecial && (
        <section className="bg-gradient-to-br from-neutral-950 via-neutral-900 to-black text-white rounded-2xl p-6 sm:p-8 border border-neutral-800 border-l-4 border-l-emerald-500 shadow-sm">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-5 mb-6 border-b border-neutral-800">
            <div>
              <span className="inline-flex items-center gap-1.5 text-emerald-400 text-xs font-black uppercase tracking-widest mb-1">
                <Sparkles className="w-4 h-4" />
                <span>Área Especial • Mais Recente</span>
              </span>
              <h2 className="text-xl sm:text-2xl font-black tracking-tight text-white">
                Guias Técnicos & Análises Especiais por Riccardo Malfer
              </h2>
            </div>
            <Link
              href="/categoria/especial"
              className="inline-flex items-center gap-2 text-xs font-extrabold text-black bg-emerald-500 hover:bg-emerald-400 uppercase tracking-wider px-4 py-2.5 rounded-lg transition-colors self-start sm:self-auto shrink-0"
            >
              <span>Ver toda a área Especial</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
            <Link
              href={`/noticia/${latestEspecial.slug}`}
              className="lg:col-span-7 group grid grid-cols-1 sm:grid-cols-12 gap-5 items-center bg-neutral-900/80 border border-neutral-800 hover:border-emerald-500/60 rounded-xl p-4 transition-all"
            >
              {latestEspecial.image_url && (
                <div className="sm:col-span-5 relative aspect-[16/10] w-full overflow-hidden rounded-lg bg-neutral-800">
                  <img
                    src={latestEspecial.image_url}
                    alt={latestEspecial.title}
                    className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    loading="lazy"
                  />
                  {latestEspecial.youtube_url && (
                    <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 bg-red-600 text-white text-[10px] font-black uppercase tracking-wider px-2 py-0.5 rounded shadow">
                      <Play className="w-2.5 h-2.5 fill-current" />
                      <span>Vídeo</span>
                    </span>
                  )}
                </div>
              )}
              <div className={`${latestEspecial.image_url ? 'sm:col-span-7' : 'sm:col-span-12'} space-y-2.5`}>
                <div className="flex flex-wrap items-center gap-1.5">
                  {getArticleCategories(latestEspecial).map((cat) => (
                    <span
                      key={cat.slug}
                      className={`text-[10px] font-black uppercase tracking-wider px-2 py-0.5 rounded ${
                        cat.slug === 'especial'
                          ? 'bg-emerald-500 text-black'
                          : 'bg-neutral-800 text-emerald-400'
                      }`}
                    >
                      {cat.name}
                    </span>
                  ))}
                </div>
                <h3 className="text-lg sm:text-xl font-black text-white group-hover:text-emerald-400 transition-colors leading-snug">
                  {latestEspecial.title}
                </h3>
                <p className="text-xs sm:text-sm text-neutral-400 line-clamp-2 leading-relaxed">
                  {formatLeadSubtitle(latestEspecial)}
                </p>
                <div className="flex items-center gap-3 text-[11px] text-neutral-400 pt-1">
                  <span>{formatDate(latestEspecial.published_at)}</span>
                  <span>•</span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3 h-3 text-emerald-500" />
                    {latestEspecial.reading_time || '3 min de leitura'}
                  </span>
                </div>
              </div>
            </Link>

            {moreEspecial.length > 0 && (
              <div className="lg:col-span-5 divide-y divide-neutral-800">
                {moreEspecial.map((item) => (
                  <Link
                    key={item.id || item.slug}
                    href={`/noticia/${item.slug}`}
                    className="group py-3 first:pt-0 last:pb-0 flex items-start justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-wider text-emerald-400 mb-1">
                        <span>{item.category_name}</span>
                        <span className="text-neutral-600">•</span>
                        <span className="text-neutral-400">{formatDate(item.published_at)}</span>
                        {item.youtube_url && (
                          <span className="inline-flex items-center gap-0.5 bg-red-600 text-white px-1.5 py-0.2 rounded text-[9px] font-black">
                            <Play className="w-2 h-2 fill-current" />
                            VÍDEO
                          </span>
                        )}
                      </div>
                      <h4 className="text-sm font-bold text-neutral-100 group-hover:text-emerald-400 transition-colors line-clamp-2 leading-snug">
                        {item.title}
                      </h4>
                    </div>
                    <ArrowRight className="w-4 h-4 text-neutral-600 group-hover:text-emerald-400 shrink-0 mt-1 transition-colors" />
                  </Link>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* Main Feed + Sidebar Grid (8 cols + 4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
        {/* Coluna Esquerda: Fluxo de Notícias Recentes */}
        <div className="lg:col-span-8 space-y-6">
          <div className="flex items-center justify-between border-b-2 border-black pb-3">
            <h2 className="text-xl font-black uppercase tracking-tight text-black flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-emerald-500" />
              {searchQuery ? `Artigos sobre "${searchQuery}"` : 'Últimas Notícias & Análises'}
            </h2>
            <span className="text-xs font-semibold text-neutral-400">
              {searchQuery
                ? `${articles.length} itens`
                : articles[0]?.published_at
                  ? `Atualizado em ${formatDate(articles[0].published_at)}`
                  : 'Acervo Editorial'}
            </span>
          </div>

          <div className="divide-y divide-neutral-200">
            {searchQuery && articles.length === 0 ? (
              <div className="py-12 text-center bg-neutral-50 rounded-xl border border-neutral-200 px-6">
                <p className="text-base font-bold text-neutral-800">
                  Nenhuma notícia encontrada para &ldquo;{searchQuery}&rdquo;.
                </p>
                <p className="text-sm text-neutral-500 mt-1 mb-4">
                  Tente pesquisar por termos como Inteligência Artificial, Robôs Humanoides, OpenAI, Anthropic ou Tesla Optimus.
                </p>
                <Link
                  href="/"
                  className="inline-flex items-center gap-2 bg-black text-white text-xs font-bold uppercase tracking-wider px-4 py-2.5 rounded hover:bg-emerald-600 transition-colors"
                >
                  Ver todas as notícias recentes
                </Link>
              </div>
            ) : feedArticles.length > 0 ? (
              feedArticles.map((article) => (
                <ArticleCard key={article.id || article.slug} article={article} />
              ))
            ) : (
              articles.map((article) => (
                <ArticleCard key={article.id || article.slug} article={article} />
              ))
            )}
          </div>

          {!searchQuery && (
            <div className="pt-6 border-t border-neutral-200 flex flex-wrap items-center justify-between gap-4">
              <span className="text-xs font-bold uppercase tracking-wider text-neutral-500">
                Explorar acervo completo:
              </span>
              <div className="flex flex-wrap items-center gap-3">
                <Link
                  href="/categoria/inteligencia-artificial"
                  className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider bg-neutral-100 hover:bg-black hover:text-white text-neutral-900 px-4 py-2.5 rounded-lg transition-colors"
                >
                  <Bot className="w-3.5 h-3.5 text-emerald-500" />
                  <span>Mais em Inteligência Artificial</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <Link
                  href="/categoria/robos-humanoides"
                  className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider bg-neutral-100 hover:bg-black hover:text-white text-neutral-900 px-4 py-2.5 rounded-lg transition-colors"
                >
                  <Cpu className="w-3.5 h-3.5 text-emerald-500" />
                  <span>Mais em Robôs Humanoides</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <Link
                  href="/categoria/saude-biotec"
                  className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider bg-neutral-100 hover:bg-black hover:text-white text-neutral-900 px-4 py-2.5 rounded-lg transition-colors"
                >
                  <HeartPulse className="w-3.5 h-3.5 text-emerald-500" />
                  <span>Saúde & Biotec</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <Link
                  href="/categoria/exploracao-espacial"
                  className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider bg-neutral-100 hover:bg-black hover:text-white text-neutral-900 px-4 py-2.5 rounded-lg transition-colors"
                >
                  <Rocket className="w-3.5 h-3.5 text-emerald-500" />
                  <span>Exploração Espacial</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <Link
                  href="/categoria/especial"
                  className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider bg-black hover:bg-emerald-500 hover:text-black text-emerald-400 px-4 py-2.5 rounded-lg transition-colors"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Área Especial</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          )}
        </div>

        {/* Coluna Direita: Sidebar TechCrunch */}
        <div className="lg:col-span-4">
          <Sidebar trendingArticles={trending} />
        </div>
      </div>

      {/* Anúncio AdSense Horizontal (Antes de Série Especial) */}
      <AdSenseSlot slotId="mid_banner_special" format="horizontal" label="PUBLICIDADE" />

      {/* Especial: Vitrine de Robôs Humanoides */}
      {humanoidArticles.length > 0 && (
        <section className="bg-neutral-950 text-white rounded-2xl p-8 my-16 relative overflow-hidden">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-neutral-800 pb-6 mb-8">
            <div>
              <span className="text-emerald-400 text-xs font-black uppercase tracking-widest flex items-center gap-2 mb-1">
                <Cpu className="w-4 h-4" />
                Série Especial
              </span>
              <h2 className="text-2xl sm:text-3xl font-black tracking-tight text-white">
                A Era dos Robôs Humanoides
              </h2>
            </div>
            <Link
              href="/categoria/robos-humanoides"
              className="inline-flex items-center gap-2 text-sm font-extrabold text-emerald-400 hover:text-emerald-300 uppercase tracking-wider"
            >
              <span>Ver todas as notícias</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {humanoidArticles.map((item) => (
              <Link
                key={item.id || item.slug}
                href={`/noticia/${item.slug}`}
                className="group flex flex-col bg-neutral-900 border border-neutral-800 rounded-xl overflow-hidden hover:border-emerald-500/50 transition-all"
              >
                {item.image_url && (
                  <div className="relative aspect-[16/10] w-full overflow-hidden bg-neutral-800">
                    <img
                      src={item.image_url}
                      alt={item.title}
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                      loading="lazy"
                    />
                  </div>
                )}
                <div className="p-5 flex flex-col flex-1">
                  <span className="text-[10px] font-bold text-emerald-400 uppercase tracking-wider mb-2">
                    Robótica Avançada
                  </span>
                  <h3 className="text-base font-bold text-white group-hover:text-emerald-400 transition-colors line-clamp-2 mb-2 leading-snug">
                    {item.title}
                  </h3>
                  <p className="text-xs text-neutral-400 line-clamp-2 mt-auto">
                    {item.excerpt}
                  </p>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
