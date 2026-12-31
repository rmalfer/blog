'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  Camera,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  Film,
  Globe,
  Play,
  PlaySquare,
  RefreshCw,
  RotateCcw,
  Search,
  Share2,
  Sparkles,
  Star,
  XCircle,
} from 'lucide-react';
import {
  SocialPlatformKey,
  SocialQueueItem,
  SocialQueueState,
  SocialQueueTargets,
  isItemAllVideosDone,
  isItemApprovedWorkDone,
  isPlatformDone,
} from '@/lib/social-queue-types';
import { formatDate } from '@/lib/utils';

type TabKey = 'pending' | 'approved' | 'done' | 'skipped';
type OriginFilter = 'all' | 'portal' | 'muse';

function getItemBucket(item: SocialQueueItem): TabKey {
  if (item.decision === 'skipped') return 'skipped';
  if (item.decision === 'approved') {
    return isItemApprovedWorkDone(item) ? 'done' : 'approved';
  }
  // pending
  if (isItemAllVideosDone(item) && isPlatformDone(item.statuses?.x)) {
    return 'done';
  }
  if (item.source_origin === 'muse') {
    const ttDone = isPlatformDone(item.statuses?.tiktok);
    const ytDone = isPlatformDone(item.statuses?.youtube);
    if (ttDone && ytDone) return 'done';
  }
  return 'pending';
}

function platformStatusLabel(status: string | undefined): string {
  switch (status) {
    case 'published':
      return 'Publicado';
    case 'scheduled':
      return 'Agendado';
    case 'inbox':
      return 'Inbox';
    case 'private':
      return 'Privado';
    case 'error':
      return 'Erro';
    default:
      return 'Pendente';
  }
}

export default function SocialQueueAdminPage() {
  const [authChecked, setAuthChecked] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [busySlug, setBusySlug] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [isLocal, setIsLocal] = useState(false);

  const [state, setState] = useState<SocialQueueState | null>(null);
  const [tab, setTab] = useState<TabKey>('pending');
  const [originFilter, setOriginFilter] = useState<OriginFilter>('all');
  const [search, setSearch] = useState('');

  useEffect(() => {
    checkAuthAndLoad();
  }, []);

  const checkAuthAndLoad = async () => {
    try {
      const meRes = await fetch('/api/admin/me', { cache: 'no-store' });
      if (!meRes.ok) {
        setIsAuthenticated(false);
        return;
      }
      setIsAuthenticated(true);
      await loadQueue();
    } catch (err) {
      console.error('Erro ao verificar sessão:', err);
    } finally {
      setAuthChecked(true);
    }
  };

  const loadQueue = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/admin/social-queue', { cache: 'no-store' });
      if (res.status === 401) {
        setIsAuthenticated(false);
        return;
      }
      const data = await res.json();
      if (data?.state) setState(data.state);
      setIsLocal(Boolean(data?.is_local));
    } catch (err) {
      console.error('Erro ao carregar fila social:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleSyncNow = async () => {
    setSyncing(true);
    setFeedback(null);
    try {
      const res = await fetch('/api/admin/social-queue', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'sync_now' }),
      });
      const data = await res.json();
      if (data?.state) setState(data.state);
      if (data?.message) setFeedback(data.message);
    } catch {
      setFeedback('Erro ao sincronizar fila social.');
    } finally {
      setSyncing(false);
    }
  };

  const updateItem = async (
    slug: string,
    payload: {
      decision?: 'pending' | 'approved' | 'skipped';
      targets?: Partial<SocialQueueTargets>;
      priority?: number;
    },
    successMsg?: string
  ) => {
    setBusySlug(slug);
    setFeedback(null);
    try {
      const res = await fetch('/api/admin/social-queue', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'update_item', slug, ...payload }),
      });
      const data = await res.json();
      if (res.ok && data?.state) {
        setState(data.state);
        if (successMsg) setFeedback(successMsg);
      }
    } catch {
      setFeedback('Erro ao salvar decisão.');
    } finally {
      setBusySlug(null);
    }
  };

  const handleBulkAction = async (
    slugs: string[],
    mode: 'approve' | 'approve_x_only' | 'skip' | 'reset',
    label: string
  ) => {
    if (slugs.length === 0) return;
    setSyncing(true);
    setFeedback(null);
    try {
      const res = await fetch('/api/admin/social-queue', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'bulk_action', slugs, mode }),
      });
      const data = await res.json();
      if (res.ok && data?.state) {
        setState(data.state);
        setFeedback(`${label}: ${data.changed || slugs.length} item(ns) atualizado(s).`);
      }
    } catch {
      setFeedback('Erro ao executar ação em lote.');
    } finally {
      setSyncing(false);
    }
  };

  const toggleTarget = (item: SocialQueueItem, platform: SocialPlatformKey) => {
    if (platform === 'instagram' && item.source_origin === 'muse') return;
    if (isPlatformDone(item.statuses?.[platform])) return;
    const nextTargets: SocialQueueTargets = {
      ...item.targets,
      [platform]: !item.targets?.[platform],
    };
    updateItem(item.slug, { targets: nextTargets });
  };

  const items = useMemo(() => state?.items || [], [state]);

  const counts = useMemo(() => {
    const c = {
      pending: 0,
      pendingMuse: 0,
      pendingPortal: 0,
      approved: 0,
      done: 0,
      skipped: 0,
    };
    for (const it of items) {
      const b = getItemBucket(it);
      c[b] += 1;
      if (b === 'pending') {
        if (it.source_origin === 'muse') c.pendingMuse += 1;
        else c.pendingPortal += 1;
      }
    }
    return c;
  }, [items]);

  const pendingMuseSlugs = useMemo(
    () =>
      items
        .filter((it) => getItemBucket(it) === 'pending' && it.source_origin === 'muse')
        .map((it) => it.slug),
    [items]
  );

  const visibleItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((it) => {
      if (getItemBucket(it) !== tab) return false;
      if (originFilter !== 'all' && it.source_origin !== originFilter) return false;
      if (!q) return true;
      return (
        it.title.toLowerCase().includes(q) ||
        it.slug.toLowerCase().includes(q) ||
        (it.category_name || '').toLowerCase().includes(q)
      );
    });
  }, [items, tab, originFilter, search]);

  if (!authChecked) {
    return (
      <div className="max-w-md mx-auto my-20 text-center text-sm text-neutral-500">
        Verificando sessão administrativa...
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="max-w-md mx-auto my-20 p-8 bg-white border border-neutral-200 rounded-2xl text-center space-y-4">
        <p className="text-sm font-bold text-neutral-700">
          Faça login no painel administrativo para acessar a Fila Social.
        </p>
        <Link
          href="/futuroadmin"
          className="inline-flex items-center gap-2 px-4 py-2.5 bg-black text-white text-xs font-extrabold uppercase rounded-lg"
        >
          Ir para o Login
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-neutral-200 pb-6">
        <div>
          <div className="flex items-center gap-3 mb-1.5">
            <Link
              href="/futuroadmin"
              className="inline-flex items-center gap-1.5 text-xs font-bold text-neutral-500 hover:text-black"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Voltar ao Admin</span>
            </Link>
            <span className="text-neutral-300">•</span>
            <span className="inline-flex items-center gap-1 text-xs font-black uppercase tracking-wider text-emerald-600">
              <Share2 className="w-3.5 h-3.5" />
              <span>Curadoria & Sincronização</span>
            </span>
          </div>
          <h1 className="text-3xl font-black text-black tracking-tight">
            Fila de Redes Sociais
          </h1>
          <p className="text-xs text-neutral-500 mt-1 max-w-2xl">
            Escolha o que merece virar vídeo no <strong>Instagram, TikTok e YouTube Shorts</strong>.
            Vídeos vindos do <strong>Instagram / Muse</strong> já chegam com TikTok e YouTube
            pré-marcados aguardando seu aval. Ao rodar{' '}
            <code className="px-1.5 py-0.5 bg-neutral-100 rounded text-[11px] font-mono">
              run_daily.bat
            </code>
            , só os itens aprovados entram na fila de renderização e publicação.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleSyncNow}
            disabled={syncing || loading}
            className="inline-flex items-center gap-2 px-4 py-2.5 bg-black hover:bg-neutral-800 text-emerald-400 text-xs font-extrabold uppercase rounded-lg transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
            <span>{isLocal ? 'Sincronizar Portal + IG' : 'Atualizar Fila'}</span>
          </button>
        </div>
      </div>

      {feedback && (
        <div className="p-3.5 text-xs font-semibold text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-xl flex items-center justify-between gap-3">
          <span>{feedback}</span>
          <button
            onClick={() => setFeedback(null)}
            className="text-emerald-700 hover:text-black font-bold"
          >
            ✕
          </button>
        </div>
      )}

      {state?.last_instagram_scan_error && (
        <div className="p-3 text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-xl">
          <strong>Aviso no último scan do Instagram:</strong> {state.last_instagram_scan_error}
        </div>
      )}

      {/* Abas / KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <button
          onClick={() => setTab('pending')}
          className={`p-4 rounded-xl border text-left transition-all ${
            tab === 'pending'
              ? 'bg-black text-white border-black shadow-sm'
              : 'bg-white text-black border-neutral-200 hover:border-neutral-400'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider opacity-75">
              Pendentes de Aval
            </span>
            <Clock className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-black mt-1">{counts.pending}</div>
          <div className="text-[11px] opacity-75 mt-1">
            {counts.pendingMuse} do IG/Muse • {counts.pendingPortal} do Portal
          </div>
        </button>

        <button
          onClick={() => setTab('approved')}
          className={`p-4 rounded-xl border text-left transition-all ${
            tab === 'approved'
              ? 'bg-emerald-600 text-white border-emerald-600 shadow-sm'
              : 'bg-white text-black border-neutral-200 hover:border-emerald-400'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider opacity-80">
              Aprovados (run_daily)
            </span>
            <Play className="w-4 h-4" />
          </div>
          <div className="text-2xl font-black mt-1">{counts.approved}</div>
          <div className="text-[11px] opacity-80 mt-1">Prontos p/ subir nas redes</div>
        </button>

        <button
          onClick={() => setTab('done')}
          className={`p-4 rounded-xl border text-left transition-all ${
            tab === 'done'
              ? 'bg-neutral-900 text-white border-neutral-900 shadow-sm'
              : 'bg-white text-black border-neutral-200 hover:border-neutral-400'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider opacity-75">
              Publicados / Em Dia
            </span>
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="text-2xl font-black mt-1">{counts.done}</div>
          <div className="text-[11px] opacity-75 mt-1">Já sincronizados</div>
        </button>

        <button
          onClick={() => setTab('skipped')}
          className={`p-4 rounded-xl border text-left transition-all ${
            tab === 'skipped'
              ? 'bg-neutral-800 text-white border-neutral-800 shadow-sm'
              : 'bg-white text-black border-neutral-200 hover:border-neutral-400'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider opacity-75">
              Ignorados
            </span>
            <XCircle className="w-4 h-4 text-neutral-400" />
          </div>
          <div className="text-2xl font-black mt-1">{counts.skipped}</div>
          <div className="text-[11px] opacity-75 mt-1">Fora dos vídeos curtos</div>
        </button>
      </div>

      {/* Barra de filtros + atalho Muse */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white p-4 rounded-xl border border-neutral-200">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-4 h-4 text-neutral-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar título ou categoria..."
              className="pl-9 pr-3 py-2 bg-neutral-50 border border-neutral-200 rounded-lg text-xs w-60 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <div className="inline-flex rounded-lg border border-neutral-200 bg-neutral-50 p-0.5 text-xs">
            {(
              [
                ['all', 'Todas origens'],
                ['muse', 'Instagram / Muse'],
                ['portal', 'Portal (Site)'],
              ] as [OriginFilter, string][]
            ).map(([k, lbl]) => (
              <button
                key={k}
                onClick={() => setOriginFilter(k)}
                className={`px-3 py-1.5 rounded-md font-bold transition-colors ${
                  originFilter === k
                    ? 'bg-black text-white'
                    : 'text-neutral-600 hover:text-black'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        {tab === 'pending' && pendingMuseSlugs.length > 0 && (
          <button
            onClick={() =>
              handleBulkAction(
                pendingMuseSlugs,
                'approve',
                'Aval concedido aos vídeos do Instagram/Muse'
              )
            }
            disabled={syncing}
            className="inline-flex items-center gap-2 px-3.5 py-2 bg-fuchsia-600 hover:bg-fuchsia-700 text-white text-xs font-extrabold uppercase rounded-lg transition-colors"
          >
            <Camera className="w-3.5 h-3.5" />
            <span>Dar Aval a todos IG/Muse ({pendingMuseSlugs.length})</span>
          </button>
        )}
      </div>

      {/* Lista de Cards */}
      {loading && !state ? (
        <div className="p-12 text-center text-sm text-neutral-500 bg-white rounded-2xl border border-neutral-200">
          Carregando fila de curadoria social...
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="p-12 text-center bg-white rounded-2xl border border-neutral-200 space-y-2">
          <p className="text-sm font-bold text-neutral-700">
            Nenhum item nesta aba com os filtros atuais.
          </p>
          <p className="text-xs text-neutral-500">
            {tab === 'pending'
              ? 'Tudo revisado! Quando novos artigos ou Reels do Instagram/Muse chegarem, aparecerão aqui.'
              : 'Mude a aba acima para ver outros itens da fila.'}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4">
          {visibleItems.map((item) => {
            const isMuse = item.source_origin === 'muse';
            const isBusy = busySlug === item.slug;
            const igDone = isPlatformDone(item.statuses?.instagram) || isMuse;
            const ttDone = isPlatformDone(item.statuses?.tiktok);
            const ytDone = isPlatformDone(item.statuses?.youtube);
            const xDone = isPlatformDone(item.statuses?.x);

            return (
              <div
                key={item.slug}
                className={`bg-white rounded-2xl border p-4 sm:p-5 transition-all ${
                  item.priority > 0 && item.decision === 'approved'
                    ? 'border-emerald-400 ring-1 ring-emerald-200'
                    : isMuse && item.decision === 'pending'
                      ? 'border-fuchsia-200 bg-fuchsia-50/20'
                      : 'border-neutral-200'
                }`}
              >
                <div className="flex flex-col md:flex-row gap-4">
                  {/* Thumbnail */}
                  <div className="w-full md:w-36 h-24 rounded-xl overflow-hidden bg-neutral-100 shrink-0 relative border border-neutral-200">
                    {item.image_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={item.image_url}
                        alt={item.title}
                        className="w-full h-full object-cover"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-neutral-400">
                        <Film className="w-6 h-6" />
                      </div>
                    )}
                    {item.priority > 0 && (
                      <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 bg-amber-400 text-black text-[10px] font-black uppercase rounded">
                        Prioridade
                      </span>
                    )}
                  </div>

                  {/* Conteúdo */}
                  <div className="flex-1 min-w-0 space-y-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      {isMuse ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-fuchsia-100 text-fuchsia-800">
                          <Camera className="w-3 h-3" />
                          <span>Instagram / Muse (Já no IG)</span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-sky-100 text-sky-800">
                          <Globe className="w-3 h-3" />
                          <span>Portal • {item.category_name}</span>
                        </span>
                      )}

                      {typeof item.virality_score === 'number' && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                          <Sparkles className="w-3 h-3" />
                          <span>Viral {item.virality_score}</span>
                        </span>
                      )}

                      <span className="text-[11px] text-neutral-400">
                        {item.published_at ? formatDate(item.published_at) : ''}
                      </span>

                      <a
                        href={isMuse ? item.instagram_url || item.article_url : item.article_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] font-bold text-neutral-500 hover:text-black ml-auto"
                      >
                        <span>{isMuse ? 'Ver Reel no IG' : 'Ver Matéria'}</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>

                    <h2 className="text-base font-extrabold text-black leading-snug">
                      {item.title}
                    </h2>

                    {item.excerpt && (
                      <p className="text-xs text-neutral-500 line-clamp-2">{item.excerpt}</p>
                    )}

                    {/* Seleção de Plataformas */}
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {/* Instagram */}
                      <PlatformChip
                        label="Instagram"
                        done={igDone}
                        doneText={isMuse ? 'Já no IG (Muse)' : platformStatusLabel(item.statuses?.instagram)}
                        selected={Boolean(item.targets?.instagram)}
                        url={item.urls?.instagram || item.instagram_url}
                        disabled={isBusy || igDone}
                        onClick={() => toggleTarget(item, 'instagram')}
                        icon={<Camera className="w-3.5 h-3.5" />}
                      />

                      {/* TikTok */}
                      <PlatformChip
                        label="TikTok"
                        done={ttDone}
                        doneText={platformStatusLabel(item.statuses?.tiktok)}
                        selected={Boolean(item.targets?.tiktok)}
                        url={item.urls?.tiktok}
                        disabled={isBusy || ttDone}
                        onClick={() => toggleTarget(item, 'tiktok')}
                        icon={<Film className="w-3.5 h-3.5" />}
                      />

                      {/* YouTube Shorts */}
                      <PlatformChip
                        label="YouTube Shorts"
                        done={ytDone}
                        doneText={platformStatusLabel(item.statuses?.youtube)}
                        selected={Boolean(item.targets?.youtube)}
                        url={item.urls?.youtube}
                        disabled={isBusy || ytDone}
                        onClick={() => toggleTarget(item, 'youtube')}
                        icon={<PlaySquare className="w-3.5 h-3.5" />}
                      />

                      {/* X.com */}
                      <PlatformChip
                        label="X.com"
                        done={xDone}
                        doneText={platformStatusLabel(item.statuses?.x)}
                        selected={Boolean(item.targets?.x)}
                        url={item.urls?.x}
                        disabled={isBusy || xDone}
                        onClick={() => toggleTarget(item, 'x')}
                        icon={<span className="font-black text-xs leading-none">𝕏</span>}
                      />
                    </div>
                  </div>

                  {/* Ações rápidas */}
                  <div className="flex md:flex-col items-stretch justify-center gap-2 md:w-44 shrink-0 border-t md:border-t-0 md:border-l border-neutral-100 pt-3 md:pt-0 md:pl-4">
                    {tab === 'pending' && (
                      <>
                        <button
                          disabled={isBusy}
                          onClick={() =>
                            updateItem(
                              item.slug,
                              { decision: 'approved', targets: item.targets },
                              `"${item.title.slice(0, 42)}..." aprovado para o próximo run_daily!`
                            )
                          }
                          className={`inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-extrabold uppercase transition-colors disabled:opacity-50 ${
                            isMuse
                              ? 'bg-fuchsia-600 hover:bg-fuchsia-700 text-white'
                              : 'bg-emerald-500 hover:bg-emerald-400 text-black'
                          }`}
                        >
                          <Check className="w-4 h-4" />
                          <span>{isMuse ? 'Dar Aval (Sync)' : 'Aprovar'}</span>
                        </button>

                        {!isMuse && (
                          <button
                            disabled={isBusy}
                            onClick={() =>
                              updateItem(
                                item.slug,
                                {
                                  decision: 'approved',
                                  targets: {
                                    instagram: false,
                                    tiktok: false,
                                    youtube: false,
                                    x: true,
                                  },
                                },
                                'Marcado apenas para o X.com (sem vídeo curto).'
                              )
                            }
                            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 bg-neutral-100 hover:bg-neutral-200 text-neutral-800 rounded-lg text-xs font-bold transition-colors disabled:opacity-50"
                          >
                            <span>Só X.com</span>
                          </button>
                        )}

                        <button
                          disabled={isBusy}
                          onClick={() =>
                            updateItem(
                              item.slug,
                              { decision: 'skipped' },
                              'Item ignorado (não entrará na fila social).'
                            )
                          }
                          className="inline-flex items-center justify-center gap-1.5 px-3 py-2 border border-neutral-200 hover:border-red-300 hover:text-red-600 text-neutral-500 rounded-lg text-xs font-bold transition-colors disabled:opacity-50"
                        >
                          <XCircle className="w-3.5 h-3.5" />
                          <span>Ignorar</span>
                        </button>
                      </>
                    )}

                    {tab === 'approved' && (
                      <>
                        <button
                          disabled={isBusy}
                          onClick={() =>
                            updateItem(
                              item.slug,
                              { priority: item.priority > 0 ? 0 : 1 },
                              item.priority > 0
                                ? 'Prioridade removida.'
                                : 'Movido para o topo da fila!'
                            )
                          }
                          className={`inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-bold transition-colors ${
                            item.priority > 0
                              ? 'bg-amber-400 text-black'
                              : 'bg-neutral-100 hover:bg-amber-100 text-neutral-800'
                          }`}
                        >
                          <Star className="w-3.5 h-3.5" />
                          <span>{item.priority > 0 ? 'Prioritário' : 'Priorizar'}</span>
                        </button>

                        <button
                          disabled={isBusy}
                          onClick={() =>
                            updateItem(item.slug, { decision: 'pending' }, 'Movido para Pendentes.')
                          }
                          className="inline-flex items-center justify-center gap-1.5 px-3 py-2 border border-neutral-200 hover:bg-neutral-50 text-neutral-600 rounded-lg text-xs font-bold"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          <span>Voltar p/ Pendente</span>
                        </button>

                        <button
                          disabled={isBusy}
                          onClick={() =>
                            updateItem(item.slug, { decision: 'skipped' }, 'Removido da fila.')
                          }
                          className="inline-flex items-center justify-center gap-1.5 px-3 py-2 border border-neutral-200 hover:border-red-300 hover:text-red-600 text-neutral-500 rounded-lg text-xs font-bold"
                        >
                          <XCircle className="w-3.5 h-3.5" />
                          <span>Ignorar</span>
                        </button>
                      </>
                    )}

                    {(tab === 'skipped' || tab === 'done') && (
                      <button
                        disabled={isBusy}
                        onClick={() =>
                          updateItem(item.slug, { decision: 'pending' }, 'Restaurado para Pendentes.')
                        }
                        className="inline-flex items-center justify-center gap-1.5 px-3 py-2 border border-neutral-200 hover:bg-neutral-50 text-neutral-700 rounded-lg text-xs font-bold"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        <span>Mover p/ Pendente</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Rodapé informativo */}
      {state?.last_sync_at && (
        <div className="text-[11px] text-neutral-400 text-right">
          Última sincronização com Python: {formatDate(state.last_sync_at)}
        </div>
      )}
    </div>
  );
}

function PlatformChip({
  label,
  done,
  doneText,
  selected,
  url,
  disabled,
  onClick,
  icon,
}: {
  label: string;
  done: boolean;
  doneText: string;
  selected: boolean;
  url?: string;
  disabled: boolean;
  onClick: () => void;
  icon: React.ReactNode;
}) {
  if (done) {
    const inner = (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
        {icon}
        <span>{label}:</span>
        <span className="font-extrabold">✓ {doneText}</span>
      </span>
    );
    if (url) {
      return (
        <a href={url} target="_blank" rel="noopener noreferrer" className="hover:opacity-80">
          {inner}
        </a>
      );
    }
    return inner;
  }

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold border transition-all disabled:opacity-50 ${
        selected
          ? 'bg-black text-white border-black shadow-xs'
          : 'bg-neutral-50 text-neutral-400 border-neutral-200 hover:border-neutral-400 hover:text-neutral-700'
      }`}
    >
      {icon}
      <span>{label}</span>
      <span
        className={`w-3.5 h-3.5 rounded flex items-center justify-center text-[10px] ${
          selected ? 'bg-emerald-400 text-black' : 'bg-neutral-200 text-neutral-500'
        }`}
      >
        {selected ? '✓' : ''}
      </span>
    </button>
  );
}
