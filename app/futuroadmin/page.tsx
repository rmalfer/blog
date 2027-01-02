'use client';

import React, { useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import { Article, SocialPlatform } from '@/lib/types';
import { formatDate } from '@/lib/utils';
import {
  articleHasCategory,
  articleHasSocialPlatform,
  getArticleCategories,
  SOCIAL_PLATFORMS,
} from '@/lib/article-meta';
import { SocialPostBadges } from '@/components/SocialPostBadges';
import {
  Shield,
  Plus,
  RefreshCw,
  Edit,
  Trash2,
  Star,
  CheckCircle,
  EyeOff,
  Layers,
  Search,
  ExternalLink,
  Bot,
  Power,
  Sparkles,
  CheckSquare,
  Square,
  ChevronLeft,
  ChevronRight,
  Lock,
  Mail,
  Play,
  Share2,
} from 'lucide-react';

const PAGE_SIZE = 50;

export default function AdminPage() {
  const [authChecked, setAuthChecked] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [adminEmail, setAdminEmail] = useState('rmalfer@gmail.com');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState('');
  const [loggingIn, setLoggingIn] = useState(false);

  const [articles, setArticles] = useState<Article[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyMessage, setBusyMessage] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [filterCat, setFilterCat] = useState('all');
  const [filterStatus, setFilterStatus] = useState<'all' | 'published' | 'inactive'>('all');
  const [filterOrigin, setFilterOrigin] = useState<'all' | 'original' | 'aggregated'>('all');
  const [filterSocial, setFilterSocial] = useState<'all' | 'any' | 'none' | SocialPlatform>('all');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [currentPage, setCurrentPage] = useState(1);

  useEffect(() => {
    checkSession();
  }, []);

  const checkSession = async () => {
    try {
      const res = await fetch('/api/admin/me', { cache: 'no-store' });
      if (res.ok) {
        const data = await res.json();
        setIsAuthenticated(true);
        if (data.email) setAdminEmail(data.email);
        await loadArticles();
      }
    } catch (err) {
      console.error('Erro ao verificar sessão:', err);
    } finally {
      setAuthChecked(true);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError('');
    setLoggingIn(true);
    try {
      const res = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: adminEmail, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        setLoginError(data.error || 'Credenciais inválidas.');
        return;
      }
      setIsAuthenticated(true);
      setPassword('');
      await loadArticles();
    } catch {
      setLoginError('Erro de conexão ao autenticar.');
    } finally {
      setLoggingIn(false);
    }
  };

  const handleLogout = async () => {
    await fetch('/api/admin/logout', { method: 'POST' });
    setIsAuthenticated(false);
    setArticles([]);
    setSelectedIds(new Set());
  };

  const loadArticles = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/admin/articles', { cache: 'no-store' });
      if (res.status === 401) {
        setIsAuthenticated(false);
        return;
      }
      const data = await res.json();
      if (res.ok && Array.isArray(data.articles)) {
        setArticles(data.articles as Article[]);
      }
    } catch (err) {
      console.error('Erro ao carregar notícias:', err);
    } finally {
      setLoading(false);
    }
  };

  const showToast = (msg: string) => {
    setFeedback(msg);
    setTimeout(() => setFeedback(null), 5000);
  };

  const toggleStatus = async (article: Article) => {
    const nextStatus = article.status === 'published' ? 'draft' : 'published';
    try {
      const res = await fetch('/api/admin/articles', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: article.id, updates: { status: nextStatus } }),
      });
      if (!res.ok) throw new Error('Falha ao atualizar status');
      setArticles((prev) =>
        prev.map((a) => (a.id === article.id ? { ...a, status: nextStatus } : a))
      );
      showToast(
        nextStatus === 'published'
          ? `Ativada no portal: "${article.title.slice(0, 50)}"`
          : `Desativada (link /noticia/${article.slug} preservado no banco).`
      );
    } catch {
      alert('Erro ao alterar status da matéria.');
    }
  };

  const toggleFeatured = async (id: string, current: boolean) => {
    try {
      const res = await fetch('/api/admin/articles', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, updates: { is_featured: !current } }),
      });
      if (!res.ok) throw new Error();
      setArticles((prev) =>
        prev.map((a) => (a.id === id ? { ...a, is_featured: !current } : a))
      );
    } catch {
      alert('Erro ao alternar destaque.');
    }
  };

  const bulkUpdateStatus = async (ids: string[], status: 'published' | 'draft', label: string) => {
    if (ids.length === 0) return;
    setBusyMessage(label);
    try {
      const res = await fetch('/api/admin/articles', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids, status }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Falha na ação em massa');

      const idSet = new Set(ids);
      setArticles((prev) =>
        prev.map((a) => (idSet.has(a.id) ? { ...a, status } : a))
      );
      setSelectedIds(new Set());
      showToast(
        status === 'published'
          ? `${data.updated} matérias ativadas no portal!`
          : `${data.updated} matérias desativadas para leitura (todos os links/slugs foram preservados!).`
      );
    } catch (err: any) {
      alert(err?.message || 'Erro ao executar ação em massa.');
    } finally {
      setBusyMessage(null);
    }
  };

  const isDeepOriginalForAdSense = (a: Article) => {
    if (a.source_url) return false;
    const cleanText = (a.content || '').replace(/<[^>]*>/g, ' ').trim();
    const words = cleanText ? cleanText.split(/\s+/).length : 0;
    return words >= 800;
  };

  const activateAdSenseReviewMode = async () => {
    const deepOriginalIds = articles.filter(isDeepOriginalForAdSense).map((a) => a.id);
    const toPauseIds = articles
      .filter((a) => !isDeepOriginalForAdSense(a) && a.status === 'published')
      .map((a) => a.id);

    if (deepOriginalIds.length === 0) {
      alert(
        'Não há artigos autorais aprofundados (900+ palavras sem fonte externa) cadastrados. Selecione manualmente os artigos que deseja manter ativos.'
      );
      return;
    }

    if (
      !confirm(
        `MODO REVISÃO ADSENSE:\n\n` +
          `• Manterá ATIVOS os ${deepOriginalIds.length} artigos autorais aprofundados (800+ palavras).\n` +
          `• Desativará temporariamente ${toPauseIds.length} matérias agregadas ou curtas (sem apagar nenhum link/slug).\n\n` +
          `Depois da aprovação do AdSense, você pode reativar todas com 1 clique. Deseja continuar?`
      )
    ) {
      return;
    }

    setBusyMessage('Aplicando Modo Revisão AdSense...');
    try {
      if (toPauseIds.length > 0) {
        const res1 = await fetch('/api/admin/articles', {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids: toPauseIds, status: 'draft' }),
        });
        if (!res1.ok) throw new Error('Falha ao desativar matérias');
      }
      const inactiveDeepOriginals = articles
        .filter((a) => isDeepOriginalForAdSense(a) && a.status !== 'published')
        .map((a) => a.id);
      if (inactiveDeepOriginals.length > 0) {
        const res2 = await fetch('/api/admin/articles', {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids: inactiveDeepOriginals, status: 'published' }),
        });
        if (!res2.ok) throw new Error('Falha ao ativar matérias autorais');
      }
      await loadArticles();
      showToast(
        `Modo Revisão AdSense aplicado! ${deepOriginalIds.length} artigos autorais aprofundados ativos e ${toPauseIds.length} matérias pausadas com links preservados.`
      );
    } catch (err: any) {
      alert(err?.message || 'Erro ao aplicar Modo Revisão AdSense.');
    } finally {
      setBusyMessage(null);
    }
  };

  const reactivateAllArticles = async () => {
    const inactiveIds = articles.filter((a) => a.status !== 'published').map((a) => a.id);
    if (inactiveIds.length === 0) {
      showToast('Todas as matérias já estão ativas no portal.');
      return;
    }
    if (
      !confirm(
        `Reativar todas as ${inactiveIds.length} matérias inativas? Todos os links originais voltarão imediatamente ao ar e ao sitemap.xml.`
      )
    ) {
      return;
    }
    await bulkUpdateStatus(inactiveIds, 'published', 'Reativando todas as matérias...');
  };

  const deleteArticle = async (id: string, title: string) => {
    if (
      !confirm(
        `Atenção: isso EXCLUI permanentemente "${title}". Se quiser apenas ocultar sem perder o link, use o botão Desativar.\n\nDeseja realmente excluir?`
      )
    ) {
      return;
    }
    try {
      const res = await fetch(`/api/admin/articles?id=${encodeURIComponent(id)}`, {
        method: 'DELETE',
      });
      if (!res.ok) throw new Error();
      setArticles((prev) => prev.filter((a) => a.id !== id));
      setSelectedIds((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
    } catch {
      alert('Erro ao excluir artigo.');
    }
  };

  const filteredArticles = useMemo(() => {
    const q = search.trim().toLowerCase();
    return articles.filter((a) => {
      const matchSearch =
        !q ||
        a.title.toLowerCase().includes(q) ||
        a.slug.toLowerCase().includes(q) ||
        a.category_name.toLowerCase().includes(q) ||
        getArticleCategories(a).some((c) => c.name.toLowerCase().includes(q));
      const matchCat = filterCat === 'all' || articleHasCategory(a, filterCat);
      const matchStatus =
        filterStatus === 'all' ||
        (filterStatus === 'published' ? a.status === 'published' : a.status !== 'published');
      const matchOrigin =
        filterOrigin === 'all' ||
        (filterOrigin === 'original' ? !a.source_url : Boolean(a.source_url));
      const matchSocial =
        filterSocial === 'all' || articleHasSocialPlatform(a, filterSocial);
      return matchSearch && matchCat && matchStatus && matchOrigin && matchSocial;
    });
  }, [articles, search, filterCat, filterStatus, filterOrigin, filterSocial]);

  const totalPages = Math.max(1, Math.ceil(filteredArticles.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const paginatedArticles = filteredArticles.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE
  );

  const toggleSelectOne = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const allFilteredSelected =
    filteredArticles.length > 0 && filteredArticles.every((a) => selectedIds.has(a.id));

  const toggleSelectAllFiltered = () => {
    if (allFilteredSelected) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredArticles.map((a) => a.id)));
    }
  };

  if (!authChecked) {
    return (
      <div className="max-w-md mx-auto my-20 text-center text-sm text-neutral-500">
        Verificando sessão administrativa...
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="max-w-md mx-auto my-16 p-8 bg-white border border-neutral-200 rounded-2xl shadow-sm">
        <div className="w-12 h-12 bg-black text-emerald-400 rounded-xl flex items-center justify-center mx-auto mb-4">
          <Shield className="w-6 h-6" />
        </div>
        <h1 className="text-2xl font-black text-black text-center">Acesso Administrativo</h1>
        <p className="text-sm text-neutral-500 mt-1 mb-6 text-center">
          Painel Editorial do Portal Um Futuro Próximo
        </p>

        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-neutral-600 mb-1">
              Usuário (E-mail)
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-neutral-400 absolute left-3 top-3.5" />
              <input
                type="email"
                placeholder="rmalfer@gmail.com"
                value={adminEmail}
                onChange={(e) => setAdminEmail(e.target.value)}
                className="w-full pl-10 pr-4 py-3 bg-neutral-50 border border-neutral-300 rounded-lg text-sm focus:outline-none focus:border-emerald-500"
                required
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-neutral-600 mb-1">
              Senha
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-neutral-400 absolute left-3 top-3.5" />
              <input
                type="password"
                placeholder="Digite sua senha"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full pl-10 pr-4 py-3 bg-neutral-50 border border-neutral-300 rounded-lg text-sm focus:outline-none focus:border-emerald-500"
                required
                autoFocus
              />
            </div>
          </div>

          {loginError && (
            <div className="p-3 text-xs font-semibold text-red-700 bg-red-50 border border-red-200 rounded-lg">
              {loginError}
            </div>
          )}

          <button
            type="submit"
            disabled={loggingIn}
            className="w-full py-3 bg-black hover:bg-emerald-600 text-white font-extrabold text-sm uppercase rounded-lg transition-colors disabled:opacity-50"
          >
            {loggingIn ? 'Autenticando...' : 'Entrar no Painel'}
          </button>
        </form>
      </div>
    );
  }

  const totalPublished = articles.filter((a) => a.status === 'published').length;
  const totalInactive = articles.length - totalPublished;
  const totalOriginals = articles.filter((a) => !a.source_url).length;
  const totalSocial = articles.filter((a) => articleHasSocialPlatform(a, 'any')).length;
  const totalFeatured = articles.filter((a) => a.is_featured).length;

  return (
    <div className="space-y-6">
      {/* Header Admin */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-neutral-200 pb-6">
        <div>
          <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-emerald-600 mb-1">
            <Shield className="w-4 h-4" />
            <span>Painel Editorial Seguro</span>
          </div>
          <h1 className="text-3xl font-black text-black tracking-tight">
            Gerenciamento de Publicações
          </h1>
          <p className="text-xs text-neutral-500 mt-0.5">
            Logado como <strong>{adminEmail}</strong> • Desativar oculta a leitura no portal sem apagar links/slugs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            href="/futuroadmin/social"
            className="inline-flex items-center gap-2 px-3.5 py-2.5 bg-fuchsia-600 hover:bg-fuchsia-700 text-white text-xs font-extrabold uppercase rounded-lg transition-colors shadow-sm"
          >
            <Share2 className="w-4 h-4" />
            <span>Fila Social</span>
          </Link>
          <Link
            href="/futuroadmin/inteligencia"
            className="inline-flex items-center gap-2 px-3.5 py-2.5 bg-black hover:bg-neutral-800 text-emerald-400 text-xs font-extrabold uppercase rounded-lg transition-colors shadow-sm"
          >
            <Sparkles className="w-4 h-4 text-emerald-400" />
            <span>Inteligência & Concorrentes</span>
          </Link>
          <Link
            href="/futuroadmin/sync"
            className="inline-flex items-center gap-2 px-3.5 py-2.5 bg-neutral-100 hover:bg-neutral-200 text-neutral-800 text-xs font-bold uppercase rounded-lg transition-colors"
          >
            <Bot className="w-4 h-4 text-emerald-600" />
            <span>Ollama / Sheets</span>
          </Link>
          <Link
            href="/futuroadmin/novo"
            className="inline-flex items-center gap-2 px-4 py-2.5 bg-emerald-500 hover:bg-emerald-400 text-black text-xs font-extrabold uppercase rounded-lg transition-colors shadow-sm"
          >
            <Plus className="w-4 h-4" />
            <span>Nova Matéria</span>
          </Link>
          <button
            onClick={handleLogout}
            className="text-xs font-bold text-neutral-500 hover:text-red-600 px-3 py-2 border border-neutral-200 rounded-lg"
          >
            Sair
          </button>
        </div>
      </div>

      {feedback && (
        <div className="p-4 bg-emerald-50 border border-emerald-300 text-emerald-900 rounded-xl text-sm font-semibold">
          {feedback}
        </div>
      )}

      {busyMessage && (
        <div className="p-4 bg-amber-50 border border-amber-300 text-amber-900 rounded-xl text-sm font-semibold flex items-center gap-2">
          <RefreshCw className="w-4 h-4 animate-spin" />
          <span>{busyMessage}</span>
        </div>
      )}

      {/* Estatísticas Rápidas */}
      <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-neutral-500">
              Total no Banco
            </span>
            <Layers className="w-4 h-4 text-neutral-400" />
          </div>
          <div className="text-2xl font-black text-black mt-1.5">{articles.length}</div>
        </div>

        <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">
              Ativas no Portal
            </span>
            <CheckCircle className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="text-2xl font-black text-emerald-700 mt-1.5">{totalPublished}</div>
        </div>

        <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-amber-800">
              Inativas (Preservadas)
            </span>
            <EyeOff className="w-4 h-4 text-amber-600" />
          </div>
          <div className="text-2xl font-black text-amber-700 mt-1.5">{totalInactive}</div>
        </div>

        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-neutral-500">
              Autorais / Perenes
            </span>
            <Sparkles className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="text-2xl font-black text-black mt-1.5">{totalOriginals}</div>
        </div>

        <div className="bg-pink-50/60 border border-pink-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-pink-700">
              Nas Redes Sociais
            </span>
            <Share2 className="w-4 h-4 text-pink-600" />
          </div>
          <div className="text-2xl font-black text-pink-700 mt-1.5">{totalSocial}</div>
        </div>

        <div className="bg-neutral-50 border border-neutral-200 rounded-xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-neutral-500">
              Destaques
            </span>
            <Star className="w-4 h-4 text-amber-500" />
          </div>
          <div className="text-2xl font-black text-amber-600 mt-1.5">{totalFeatured}</div>
        </div>
      </div>

      {/* Atalhos rápidos AdSense */}
      <div className="bg-neutral-950 text-white rounded-xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-l-4 border-emerald-500">
        <div>
          <div className="text-xs font-black uppercase tracking-wider text-emerald-400">
            Controle Rápido para Aprovação no Google AdSense
          </div>
          <p className="text-xs text-neutral-300 mt-1 max-w-2xl">
            Ative o <strong>Modo Revisão AdSense</strong> para exibir apenas os artigos autorais aprofundados enquanto oculta temporariamente as notícias agregadas — mantendo 100% dos slugs/links salvos no Supabase para reativação em 1 clique depois.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={activateAdSenseReviewMode}
            disabled={Boolean(busyMessage)}
            className="px-4 py-2.5 bg-emerald-500 hover:bg-emerald-400 text-black text-xs font-extrabold uppercase rounded-lg transition-colors disabled:opacity-50"
          >
            Modo Revisão AdSense ({articles.filter(isDeepOriginalForAdSense).length} autorais)
          </button>
          <button
            onClick={reactivateAllArticles}
            disabled={Boolean(busyMessage) || totalInactive === 0}
            className="px-4 py-2.5 bg-neutral-800 hover:bg-neutral-700 text-white text-xs font-bold uppercase rounded-lg transition-colors disabled:opacity-40"
          >
            Reativar Todas ({totalInactive})
          </button>
        </div>
      </div>

      {/* Barra de Filtros */}
      <div className="flex flex-col lg:flex-row gap-3 justify-between items-stretch lg:items-center bg-neutral-50 p-4 rounded-xl border border-neutral-200">
        <div className="relative flex-1 min-w-[220px]">
          <input
            type="text"
            placeholder="Buscar por título, slug ou categoria..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-9 pr-4 py-2 text-sm bg-white border border-neutral-300 rounded-lg focus:outline-none focus:border-emerald-500"
          />
          <Search className="w-4 h-4 text-neutral-400 absolute left-3 top-2.5" />
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={filterStatus}
            onChange={(e) => {
              setFilterStatus(e.target.value as any);
              setCurrentPage(1);
            }}
            className="px-3 py-2 text-xs font-bold bg-white border border-neutral-300 rounded-lg focus:outline-none focus:border-emerald-500"
          >
            <option value="all">Todos os status ({articles.length})</option>
            <option value="published">Somente Ativas ({totalPublished})</option>
            <option value="inactive">Somente Inativas ({totalInactive})</option>
          </select>

          <select
            value={filterOrigin}
            onChange={(e) => {
              setFilterOrigin(e.target.value as any);
              setCurrentPage(1);
            }}
            className="px-3 py-2 text-xs font-bold bg-white border border-neutral-300 rounded-lg focus:outline-none focus:border-emerald-500"
          >
            <option value="all">Todas as origens</option>
            <option value="original">Autorais / Perenes ({totalOriginals})</option>
            <option value="aggregated">Notícias com fonte ({articles.length - totalOriginals})</option>
          </select>

          <select
            value={filterSocial}
            onChange={(e) => {
              setFilterSocial(e.target.value as any);
              setCurrentPage(1);
            }}
            className="px-3 py-2 text-xs font-bold bg-white border border-neutral-300 rounded-lg focus:outline-none focus:border-emerald-500"
          >
            <option value="all">Redes Sociais: Todas</option>
            <option value="any">Publicadas nas Redes ({totalSocial})</option>
            <option value="none">Ainda não postadas ({articles.length - totalSocial})</option>
            {SOCIAL_PLATFORMS.map((p) => (
              <option key={p.id} value={p.id}>
                Somente {p.name}
              </option>
            ))}
          </select>

          <select
            value={filterCat}
            onChange={(e) => {
              setFilterCat(e.target.value);
              setCurrentPage(1);
            }}
            className="px-3 py-2 text-xs font-bold bg-white border border-neutral-300 rounded-lg focus:outline-none focus:border-emerald-500"
          >
            <option value="all">Todas as categorias</option>
            <option value="especial">Especial</option>
            <option value="inteligencia-artificial">Inteligência Artificial</option>
            <option value="robos-humanoides">Robôs Humanoides</option>
            <option value="saude-biotec">Saúde & Biotec</option>
            <option value="exploracao-espacial">Exploração Espacial</option>
            <option value="startups-futuro">Startups & Futuro</option>
          </select>

          <button
            onClick={loadArticles}
            disabled={loading}
            className="p-2 bg-white border border-neutral-300 hover:bg-neutral-100 rounded-lg text-neutral-700 transition-colors"
            title="Recarregar"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Barra de Ações em Massa quando há itens selecionados */}
      {selectedIds.size > 0 && (
        <div className="bg-emerald-50 border border-emerald-300 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs font-extrabold text-emerald-950 uppercase tracking-wider">
            {selectedIds.size} {selectedIds.size === 1 ? 'matéria selecionada' : 'matérias selecionadas'}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() =>
                bulkUpdateStatus(
                  Array.from(selectedIds),
                  'published',
                  `Ativando ${selectedIds.size} matérias...`
                )
              }
              disabled={Boolean(busyMessage)}
              className="px-3.5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold uppercase rounded-lg"
            >
              Ativar Selecionadas
            </button>
            <button
              onClick={() =>
                bulkUpdateStatus(
                  Array.from(selectedIds),
                  'draft',
                  `Desativando ${selectedIds.size} matérias...`
                )
              }
              disabled={Boolean(busyMessage)}
              className="px-3.5 py-2 bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold uppercase rounded-lg"
            >
              Desativar Selecionadas
            </button>
            <button
              onClick={() => setSelectedIds(new Set())}
              className="px-3 py-2 text-xs font-bold text-neutral-600 hover:text-black"
            >
              Limpar seleção
            </button>
          </div>
        </div>
      )}

      {/* Tabela de Artigos */}
      <div className="bg-white border border-neutral-200 rounded-xl overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-neutral-100 border-b border-neutral-200 text-xs font-black uppercase tracking-wider text-neutral-600">
              <tr>
                <th className="pl-4 pr-2 py-3.5 w-10">
                  <button
                    type="button"
                    onClick={toggleSelectAllFiltered}
                    title={allFilteredSelected ? 'Desmarcar todas' : 'Selecionar todas filtradas'}
                    className="text-neutral-600 hover:text-black"
                  >
                    {allFilteredSelected ? (
                      <CheckSquare className="w-4 h-4 text-emerald-600" />
                    ) : (
                      <Square className="w-4 h-4" />
                    )}
                  </button>
                </th>
                <th className="px-4 py-3.5">Matéria ({filteredArticles.length})</th>
                <th className="px-3 py-3.5">Categoria</th>
                <th className="px-3 py-3.5">Redes Sociais</th>
                <th className="px-3 py-3.5">Visibilidade no Portal</th>
                <th className="px-3 py-3.5">Destaque</th>
                <th className="px-3 py-3.5">Data</th>
                <th className="px-4 py-3.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-200">
              {paginatedArticles.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-6 py-12 text-center text-neutral-400">
                    {loading
                      ? 'Carregando notícias do Supabase...'
                      : 'Nenhuma matéria encontrada para os filtros selecionados.'}
                  </td>
                </tr>
              ) : (
                paginatedArticles.map((article) => {
                  const isActive = article.status === 'published';
                  const isSelected = selectedIds.has(article.id);
                  const isOriginal = !article.source_url;
                  const readHref = isActive
                    ? `/noticia/${article.slug}`
                    : `/noticia/${article.slug}?preview=1`;
                  return (
                    <tr
                      key={article.id}
                      className={`transition-colors ${
                        !isActive ? 'bg-neutral-50/70 opacity-80' : 'hover:bg-neutral-50/80'
                      }`}
                    >
                      <td className="pl-4 pr-2 py-3.5">
                        <button
                          type="button"
                          onClick={() => toggleSelectOne(article.id)}
                          className="text-neutral-500 hover:text-black"
                        >
                          {isSelected ? (
                            <CheckSquare className="w-4 h-4 text-emerald-600" />
                          ) : (
                            <Square className="w-4 h-4" />
                          )}
                        </button>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex items-center gap-3 max-w-lg">
                          {article.image_url && (
                            <img
                              src={article.image_url}
                              alt=""
                              className="w-12 h-10 object-cover rounded bg-neutral-100 shrink-0"
                              loading="lazy"
                            />
                          )}
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              {isOriginal && (
                                <span className="text-[10px] font-black uppercase bg-emerald-500 text-black px-1.5 py-0.5 rounded shrink-0">
                                  Autoral
                                </span>
                              )}
                              {article.youtube_url && (
                                <span className="inline-flex items-center gap-0.5 text-[10px] font-black uppercase bg-red-600 text-white px-1.5 py-0.5 rounded shrink-0">
                                  <Play className="w-2.5 h-2.5 fill-current" />
                                  Vídeo
                                </span>
                              )}
                              <Link
                                href={readHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="font-bold text-black hover:text-emerald-600 hover:underline line-clamp-1"
                                title={
                                  isActive
                                    ? 'Abrir matéria no portal (nova aba)'
                                    : 'Pré-visualizar matéria inativa em nova aba'
                                }
                              >
                                {article.title}
                              </Link>
                            </div>
                            <Link
                              href={readHref}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-xs text-neutral-400 hover:text-emerald-600 font-mono line-clamp-1 inline-block"
                              title={
                                isActive
                                  ? 'Abrir matéria no portal (nova aba)'
                                  : 'Pré-visualizar matéria inativa em nova aba'
                              }
                            >
                              /noticia/{article.slug}
                            </Link>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3.5">
                        <div className="flex flex-wrap gap-1">
                          {getArticleCategories(article).map((cat) => (
                            <span
                              key={cat.slug}
                              className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full whitespace-nowrap ${
                                cat.slug === 'especial'
                                  ? 'bg-neutral-900 text-emerald-400'
                                  : 'text-emerald-700 bg-emerald-50'
                              }`}
                            >
                              {cat.name}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="px-3 py-3.5">
                        <SocialPostBadges article={article} variant="admin" />
                      </td>
                      <td className="px-3 py-3.5 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => toggleStatus(article)}
                          title={
                            isActive
                              ? 'Clique para desativar (mantém o link salvo)'
                              : 'Clique para reativar no site'
                          }
                          className={`inline-flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-full transition-colors ${
                            isActive
                              ? 'bg-emerald-100 text-emerald-800 hover:bg-amber-100 hover:text-amber-900'
                              : 'bg-neutral-200 text-neutral-700 hover:bg-emerald-100 hover:text-emerald-800'
                          }`}
                        >
                          <Power className="w-3.5 h-3.5" />
                          <span>{isActive ? 'Ativa' : 'Inativa'}</span>
                        </button>
                      </td>
                      <td className="px-3 py-3.5 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => toggleFeatured(article.id, article.is_featured)}
                          title={article.is_featured ? 'Remover destaque' : 'Fixar como destaque'}
                          className={`p-1.5 rounded transition-colors ${
                            article.is_featured
                              ? 'text-amber-500 bg-amber-50'
                              : 'text-neutral-300 hover:text-amber-400'
                          }`}
                        >
                          <Star className="w-4 h-4 fill-current" />
                        </button>
                      </td>
                      <td className="px-3 py-3.5 whitespace-nowrap text-xs text-neutral-500">
                        {formatDate(article.published_at)}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap text-right space-x-1">
                        <Link
                          href={readHref}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={`inline-block p-1.5 rounded ${
                            isActive
                              ? 'text-neutral-400 hover:text-black'
                              : 'text-amber-500 hover:text-amber-700 hover:bg-amber-50'
                          }`}
                          title={
                            isActive
                              ? 'Abrir no portal (nova aba)'
                              : 'Ler prévia da matéria inativa (nova aba)'
                          }
                        >
                          <ExternalLink className="w-4 h-4" />
                        </Link>
                        <Link
                          href={`/futuroadmin/editar/${article.id}`}
                          className="inline-block p-1.5 text-neutral-400 hover:text-emerald-600 rounded"
                          title="Editar"
                        >
                          <Edit className="w-4 h-4" />
                        </Link>
                        <button
                          type="button"
                          onClick={() => deleteArticle(article.id, article.title)}
                          className="p-1.5 text-neutral-400 hover:text-red-600 rounded"
                          title="Excluir permanentemente"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Paginação do Admin */}
        {totalPages > 1 && (
          <div className="px-4 py-3 bg-neutral-50 border-t border-neutral-200 flex items-center justify-between text-xs">
            <span className="text-neutral-500 font-semibold">
              Página {safePage} de {totalPages} • Mostrando {paginatedArticles.length} de{' '}
              {filteredArticles.length} matérias
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 bg-white border border-neutral-300 rounded font-bold disabled:opacity-40"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Anterior
              </button>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 bg-white border border-neutral-300 rounded font-bold disabled:opacity-40"
              >
                Próxima
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
