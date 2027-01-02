'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  IntelligenceHubState,
  IntelligenceQualityAudit,
  ProductionQueueItem,
} from '@/lib/intelligence-types';
import {
  ArrowLeft,
  BarChart3,
  Bot,
  CheckCircle,
  CheckSquare,
  Clock,
  Copy,
  Database,
  ExternalLink,
  Eye,
  Flame,
  Globe,
  Layers,
  ListChecks,
  Play,
  Plus,
  Power,
  Radar,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Square,
  Target,
  Trash2,
  TrendingUp,
  Video,
  Volume2,
  Zap,
} from 'lucide-react';

type TabId = 'overview' | 'queue' | 'metrics' | 'competitors' | 'quality' | 'setup';

export default function InteligenciaAdminPage() {
  const router = useRouter();
  const [authorized, setAuthorized] = useState(false);
  const [loading, setLoading] = useState(true);
  const [runningScan, setRunningScan] = useState<string | null>(null);
  const [canRunLocalPython, setCanRunLocalPython] = useState(false);
  const [state, setState] = useState<IntelligenceHubState | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [scanLog, setScanLog] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<TabId>('overview');

  // Filtros internos
  const [compCatFilter, setCompCatFilter] = useState('all');
  const [compPlatFilter, setCompPlatFilter] = useState('all');
  const [qualityTypeFilter, setQualityTypeFilter] = useState<'all' | 'reel' | 'article'>('all');
  const [qualityGateFilter, setQualityGateFilter] = useState('all');
  const [selectedAudit, setSelectedAudit] = useState<IntelligenceQualityAudit | null>(null);
  const [portalSearch, setPortalSearch] = useState('');
  const [socialOriginFilter, setSocialOriginFilter] = useState<'all' | 'portal_local' | 'externo_muse'>('all');

  // Form Novo Concorrente
  const [newCompName, setNewCompName] = useState('');
  const [newCompPlatform, setNewCompPlatform] = useState<'portal' | 'youtube' | 'tiktok' | 'instagram'>('portal');
  const [newCompCategory, setNewCompCategory] = useState('inteligencia-artificial');
  const [newCompUrl, setNewCompUrl] = useState('');
  const [newCompFeed, setNewCompFeed] = useState('');

  // SQL Modal / Preview
  const [sqlText, setSqlText] = useState<string | null>(null);

  useEffect(() => {
    checkAndLoad();
  }, []);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 5500);
  };

  const checkAndLoad = async () => {
    setLoading(true);
    try {
      const me = await fetch('/api/admin/me', { cache: 'no-store' });
      if (!me.ok) {
        router.replace('/futuroadmin');
        return;
      }
      setAuthorized(true);

      const res = await fetch('/api/admin/intelligence', { cache: 'no-store' });
      if (res.ok) {
        const data = await res.json();
        setState(data.state);
        setCanRunLocalPython(Boolean(data.canRunLocalPython));
        if (data.state?.quality_audits?.length && !selectedAudit) {
          setSelectedAudit(data.state.quality_audits[0]);
        }
      }
    } catch (err) {
      console.error('Erro ao carregar inteligência:', err);
    } finally {
      setLoading(false);
    }
  };

  const triggerScan = async (mode: 'run' | 'metrics' | 'competitors' | 'audit' | 'process-queue') => {
    if (!canRunLocalPython) {
      await checkAndLoad();
      notify('Dados recarregados do Supabase! Para nova varredura zero-token, rode run_daily.bat no PC.');
      return;
    }
    const labels = {
      run: 'Executando ciclo completo zero-token (Métricas + Concorrentes + Quality Score)...',
      metrics: 'Coletando métricas próprias (Portal + Redes)...',
      competitors: 'Varrendo concorrentes (RSS + YouTube yt-dlp + Google Trends)...',
      audit: 'Auditando artigos, áudio LUFS (FFmpeg) e vídeo (OpenCV)...',
      'process-queue': 'Processando oportunidades marcadas na fila (Ollama Gemma + Supabase + Social)...',
    };
    setRunningScan(labels[mode]);
    setScanLog(null);
    try {
      const res = await fetch('/api/admin/intelligence', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'run_local_scan', mode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Erro ao executar script local');
      setState(data.state);
      if (data.log) setScanLog(data.log);
      if (data.state?.quality_audits?.length) {
        setSelectedAudit(data.state.quality_audits[0]);
      }
      notify('Inteligência atualizada localmente com zero consumo de tokens e sincronizada no Supabase!');
    } catch (err: any) {
      alert(err?.message || 'Falha ao executar varredura local.');
    } finally {
      setRunningScan(null);
    }
  };

  const handleAddCompetitor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCompName.trim() || !newCompUrl.trim()) return;
    try {
      const res = await fetch('/api/admin/intelligence', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'add_competitor',
          name: newCompName,
          platform: newCompPlatform,
          category_slug: newCompCategory,
          handle_or_url: newCompUrl,
          feed_url: newCompFeed,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      setState(data.state);
      setNewCompName('');
      setNewCompUrl('');
      setNewCompFeed('');
      notify('Concorrente adicionado ao radar! Clique em "Atualizar Concorrentes" para coletar os posts dele.');
    } catch (err: any) {
      alert(err?.message || 'Erro ao adicionar concorrente.');
    }
  };

  const handleCompetitorAction = async (action: 'toggle_competitor' | 'delete_competitor', id: string) => {
    if (action === 'delete_competitor' && !confirm('Remover este concorrente do monitoramento?')) return;
    const res = await fetch('/api/admin/intelligence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, id }),
    });
    if (res.ok) {
      const data = await res.json();
      setState(data.state);
    }
  };

  const handleAuditDecision = async (
    audit: IntelligenceQualityAudit,
    decision: 'approved' | 'revision_requested'
  ) => {
    const res = await fetch('/api/admin/intelligence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action: 'decide_audit',
        slug: audit.slug,
        content_type: audit.content_type,
        version_hash: audit.version_hash,
        decision,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      setState(data.state);
      const updated = (data.state.quality_audits || []).find(
        (x: IntelligenceQualityAudit) =>
          x.slug === audit.slug &&
          x.content_type === audit.content_type &&
          x.version_hash === audit.version_hash
      );
      if (updated) setSelectedAudit(updated);
      notify(
        decision === 'approved'
          ? `Versão #${audit.version_hash.slice(0, 8)} aprovada e registrada!`
          : `Revisão solicitada para #${audit.version_hash.slice(0, 8)}.`
      );
    }
  };

  const handleToggleQueueItem = async (item: Partial<ProductionQueueItem> & { id: string; topic: string }) => {
    try {
      const wasQueued = (state?.production_queue || []).some(
        (q) => q.id === item.id && q.status === 'queued'
      );
      const res = await fetch('/api/admin/intelligence', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'toggle_queue_item', item }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Erro ao atualizar fila');
      setState(data.state);
      notify(
        wasQueued
          ? `Removido da fila do run_daily: "${item.topic}"`
          : `✅ Marcado para o run_daily: "${item.topic}"`
      );
    } catch (err: any) {
      alert(err?.message || 'Erro ao atualizar fila de produção.');
    }
  };

  const handleUpdateQueueItem = async (
    id: string,
    patch: { publish_mode?: 'published' | 'draft'; target_social?: boolean; reset_status?: boolean }
  ) => {
    const res = await fetch('/api/admin/intelligence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'update_queue_item', id, ...patch }),
    });
    if (res.ok) {
      const data = await res.json();
      setState(data.state);
    }
  };

  const handleRemoveQueueItem = async (id: string) => {
    const res = await fetch('/api/admin/intelligence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'remove_queue_item', id }),
    });
    if (res.ok) {
      const data = await res.json();
      setState(data.state);
      notify('Item removido da fila do run_daily.');
    }
  };

  const handleClearDoneQueue = async () => {
    const res = await fetch('/api/admin/intelligence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'clear_done_queue' }),
    });
    if (res.ok) {
      const data = await res.json();
      setState(data.state);
      notify('Itens concluídos removidos da lista.');
    }
  };

  const loadSqlMigration = async () => {
    const res = await fetch('/api/admin/intelligence?sql=1');
    if (res.ok) {
      const data = await res.json();
      setSqlText(data.sql || '');
    }
  };

  const copyText = async (txt: string, msg = 'Copiado para a área de transferência!') => {
    try {
      await navigator.clipboard.writeText(txt);
      notify(msg);
    } catch {
      alert('Não foi possível copiar automaticamente.');
    }
  };

  const summary = state?.own_metrics?.summary || {};
  const audits = state?.quality_audits || [];
  const trends = state?.trends || [];
  const competitors = state?.competitors || [];
  const compItems = state?.competitor_items || [];
  const socialPosts = state?.own_metrics?.social_posts || [];
  const portalArticles = state?.own_metrics?.portal_articles || [];
  const recs = state?.recommendations || [];
  const productionQueue = state?.production_queue || [];

  const queueMap = useMemo(() => {
    const m = new Map<string, ProductionQueueItem>();
    for (const q of productionQueue) {
      m.set(q.id, q);
    }
    return m;
  }, [productionQueue]);

  const queuedCount = useMemo(
    () => productionQueue.filter((q) => q.status === 'queued').length,
    [productionQueue]
  );

  const avgQuality = useMemo(() => {
    if (!audits.length) return 0;
    return Math.round((audits.reduce((s, a) => s + (a.quality_score || 0), 0) / audits.length) * 10) / 10;
  }, [audits]);

  const avgReelVirality = useMemo(() => {
    const reels = audits.filter((a) => a.content_type === 'reel');
    const pool = reels.length ? reels : audits;
    if (!pool.length) return 0;
    return Math.round((pool.reduce((s, a) => s + (a.virality_score || 0), 0) / pool.length) * 10) / 10;
  }, [audits]);

  const contentGapsCount = useMemo(
    () => trends.filter((t) => !t.already_covered).length,
    [trends]
  );

  const filteredCompItems = useMemo(() => {
    return compItems.filter((it) => {
      const okCat = compCatFilter === 'all' || it.category_slug === compCatFilter;
      const okPlat = compPlatFilter === 'all' || it.platform === compPlatFilter;
      return okCat && okPlat;
    });
  }, [compItems, compCatFilter, compPlatFilter]);

  const filteredAudits = useMemo(() => {
    return audits.filter((a) => {
      const okType = qualityTypeFilter === 'all' || a.content_type === qualityTypeFilter;
      const okGate = qualityGateFilter === 'all' || a.gate_status === qualityGateFilter;
      return okType && okGate;
    });
  }, [audits, qualityTypeFilter, qualityGateFilter]);

  const filteredPortalMetrics = useMemo(() => {
    const q = portalSearch.trim().toLowerCase();
    if (!q) return portalArticles.slice(0, 80);
    return portalArticles
      .filter((a) => a.title.toLowerCase().includes(q) || a.slug.toLowerCase().includes(q))
      .slice(0, 80);
  }, [portalArticles, portalSearch]);

  const filteredSocialPosts = useMemo(() => {
    if (socialOriginFilter === 'all') return socialPosts;
    return socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === socialOriginFilter);
  }, [socialPosts, socialOriginFilter]);

  const originComparison = summary.origin_comparison || {
    portal_local: {
      posts: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'portal_local').length,
      views: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'portal_local').reduce((s, x) => s + (x.views_count || 0), 0),
      avg_views: 0,
      likes: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'portal_local').reduce((s, x) => s + (x.likes_count || 0), 0),
    },
    externo_muse: {
      posts: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'externo_muse').length,
      views: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'externo_muse').reduce((s, x) => s + (x.views_count || 0), 0),
      avg_views: 0,
      likes: socialPosts.filter((p) => (p.source_origin || (p.slug ? 'portal_local' : 'externo_muse')) === 'externo_muse').reduce((s, x) => s + (x.likes_count || 0), 0),
    },
  };

  if (!authorized || (loading && !state)) {
    return (
      <div className="max-w-5xl mx-auto py-20 text-center text-sm text-neutral-500">
        Carregando Cockpit de Inteligência & Concorrentes...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Top Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-neutral-200 pb-5">
        <div>
          <div className="flex items-center gap-3 mb-1.5">
            <Link
              href="/futuroadmin"
              className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-neutral-500 hover:text-black"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Publicações</span>
            </Link>
            <span className="text-neutral-300">/</span>
            <span className="inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider text-emerald-600">
              <Sparkles className="w-3.5 h-3.5" />
              <span>AI Content Intelligence (Zero-Token)</span>
            </span>
          </div>
          <h1 className="text-3xl font-black text-black tracking-tight">
            Métricas, Concorrentes & Quality Gate
          </h1>
          <p className="text-xs text-neutral-500 mt-0.5">
            Última sincronização:{' '}
            <strong>
              {state?.updated_at
                ? new Date(state.updated_at).toLocaleString('pt-BR')
                : 'Aguardando primeira coleta'}
            </strong>{' '}
            • Processamento 100% local via scripts Python sem consumo de tokens pagos.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={() => triggerScan('run')}
            disabled={Boolean(runningScan)}
            className="inline-flex items-center gap-2 px-4 py-2.5 bg-emerald-500 hover:bg-emerald-400 text-black text-xs font-extrabold uppercase rounded-lg transition-colors shadow-sm disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${runningScan ? 'animate-spin' : ''}`} />
            <span>
              {canRunLocalPython ? 'Atualizar Tudo Local (0 Tokens)' : 'Recarregar Dados'}
            </span>
          </button>
          <Link
            href="/futuroadmin/sync"
            className="inline-flex items-center gap-2 px-3.5 py-2.5 bg-neutral-100 hover:bg-neutral-200 text-neutral-800 text-xs font-bold uppercase rounded-lg"
          >
            <Bot className="w-4 h-4 text-emerald-600" />
            <span>Ollama / Sheets</span>
          </Link>
        </div>
      </div>

      {toast && (
        <div className="p-4 bg-emerald-50 border border-emerald-300 text-emerald-950 rounded-xl text-sm font-semibold">
          {toast}
        </div>
      )}

      {runningScan && (
        <div className="p-4 bg-neutral-950 text-emerald-400 border border-emerald-500/40 rounded-xl text-xs font-bold flex items-center gap-3">
          <RefreshCw className="w-4 h-4 animate-spin shrink-0" />
          <span>{runningScan}</span>
        </div>
      )}

      {/* Navegação por Abas */}
      <div className="flex flex-wrap gap-2 border-b border-neutral-200 pb-3">
        {[
          { id: 'overview', label: 'Visão Geral & Insights', icon: Sparkles, badge: recs.length },
          { id: 'queue', label: 'Fila run_daily', icon: ListChecks, badge: queuedCount },
          { id: 'metrics', label: 'Métricas & Redes Sociais', icon: BarChart3, badge: socialPosts.length },
          { id: 'competitors', label: 'Concorrentes & Content Gaps', icon: Radar, badge: contentGapsCount },
          { id: 'quality', label: 'Quality Gate & Pontuação Viral', icon: ShieldCheck, badge: audits.length },
          { id: 'setup', label: 'Automação Local & SQL', icon: Database },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as TabId)}
              className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-xs font-extrabold uppercase tracking-wider transition-colors ${
                active
                  ? 'bg-black text-emerald-400 shadow-sm'
                  : 'bg-neutral-100 text-neutral-700 hover:bg-neutral-200'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{tab.label}</span>
              {typeof tab.badge === 'number' && tab.badge > 0 && (
                <span
                  className={`px-1.5 py-0.5 text-[10px] rounded-full ${
                    active ? 'bg-emerald-500 text-black' : 'bg-white text-neutral-800'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* ===================================================================== */}
      {/* ABA 1: VISÃO GERAL & RECOMENDAÇÕES                                    */}
      {/* ===================================================================== */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          {/* 6 KPIs Executivos */}
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
            <div className="bg-white border border-neutral-200 rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-neutral-500">
                <span>Artigos Ativos</span>
                <Layers className="w-4 h-4 text-neutral-400" />
              </div>
              <div className="text-2xl font-black text-black mt-1.5">
                {summary.portal_published_articles ?? 0}
              </div>
              <div className="text-[11px] text-emerald-700 font-semibold mt-0.5">
                {summary.portal_adsense_ready_800w ?? 0} autorais 800w+
              </div>
            </div>

            <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-emerald-800">
                <span>Quality Score</span>
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
              </div>
              <div className="text-2xl font-black text-emerald-800 mt-1.5">
                {avgQuality}/100
              </div>
              <div className="text-[11px] text-emerald-700 font-semibold mt-0.5">
                {audits.length} peças auditadas
              </div>
            </div>

            <div className="bg-neutral-950 text-white rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-emerald-400">
                <span>Pontuação Viral</span>
                <Zap className="w-4 h-4 text-emerald-400" />
              </div>
              <div className="text-2xl font-black text-white mt-1.5">
                {avgReelVirality}/100
              </div>
              <div className="text-[11px] text-neutral-400 font-semibold mt-0.5">
                11 sinais (Reels / Artigos)
              </div>
            </div>

            <div className="bg-pink-50/70 border border-pink-200 rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-pink-800">
                <span>Posts Sociais</span>
                <Video className="w-4 h-4 text-pink-600" />
              </div>
              <div className="text-2xl font-black text-pink-800 mt-1.5">
                {socialPosts.length}
              </div>
              <div className="text-[11px] text-pink-700 font-semibold mt-0.5">
                {summary.ig_likes_total ?? 0} likes IG • {summary.social_unposted_published ?? 0} na fila
              </div>
            </div>

            <div className="bg-amber-50/80 border border-amber-200 rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-amber-900">
                <span>Content Gaps</span>
                <Flame className="w-4 h-4 text-amber-600" />
              </div>
              <div className="text-2xl font-black text-amber-800 mt-1.5">
                {contentGapsCount}
              </div>
              <div className="text-[11px] text-amber-800 font-semibold mt-0.5">
                Pautas quentes inéditas
              </div>
            </div>

            <div className="bg-white border border-neutral-200 rounded-xl p-4">
              <div className="flex items-center justify-between text-[11px] font-bold uppercase text-neutral-500">
                <span>Radar Mercado</span>
                <Radar className="w-4 h-4 text-neutral-400" />
              </div>
              <div className="text-2xl font-black text-black mt-1.5">
                {compItems.length}
              </div>
              <div className="text-[11px] text-neutral-500 font-semibold mt-0.5">
                {competitors.filter((c) => c.is_active).length} concorrentes ativos
              </div>
            </div>
          </div>

          {/* Recomendações Estratégicas Acionáveis */}
          <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-black uppercase tracking-wider text-emerald-600">
                  Estrategista Local (Zero-Token)
                </div>
                <h2 className="text-xl font-black text-black">
                  Próximas Ações Recomendadas por Impacto
                </h2>
              </div>
              {canRunLocalPython && (
                <div className="flex gap-2">
                  <button
                    onClick={() => triggerScan('metrics')}
                    disabled={Boolean(runningScan)}
                    className="px-3 py-1.5 text-xs font-bold bg-neutral-100 hover:bg-neutral-200 rounded-lg"
                  >
                    Só Métricas
                  </button>
                  <button
                    onClick={() => triggerScan('competitors')}
                    disabled={Boolean(runningScan)}
                    className="px-3 py-1.5 text-xs font-bold bg-neutral-100 hover:bg-neutral-200 rounded-lg"
                  >
                    Só Concorrentes
                  </button>
                  <button
                    onClick={() => triggerScan('audit')}
                    disabled={Boolean(runningScan)}
                    className="px-3 py-1.5 text-xs font-bold bg-neutral-100 hover:bg-neutral-200 rounded-lg"
                  >
                    Só Quality Gate
                  </button>
                </div>
              )}
            </div>

            {recs.length === 0 ? (
              <div className="p-8 text-center text-sm text-neutral-500 bg-neutral-50 rounded-xl">
                Clique em <strong>Atualizar Tudo Local (0 Tokens)</strong> ou execute{' '}
                <code className="font-mono bg-neutral-200 px-1.5 py-0.5 rounded">
                  python main_intelligence.py run
                </code>{' '}
                para gerar o diagnóstico completo.
              </div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {recs.map((r) => (
                  <div
                    key={r.id}
                    className="p-4 rounded-xl border border-neutral-200 bg-neutral-50/60 flex flex-col justify-between gap-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`text-[10px] font-black uppercase px-2 py-0.5 rounded ${
                            r.priority === 'high'
                              ? 'bg-emerald-500 text-black'
                              : r.priority === 'medium'
                              ? 'bg-amber-200 text-amber-950'
                              : 'bg-neutral-200 text-neutral-700'
                          }`}
                        >
                          Prioridade {r.priority === 'high' ? 'Alta' : r.priority === 'medium' ? 'Média' : 'Normal'}
                        </span>
                        {r.metric_badge && (
                          <span className="text-[11px] font-mono font-bold text-neutral-600 bg-white px-2 py-0.5 border border-neutral-200 rounded">
                            {r.metric_badge}
                          </span>
                        )}
                      </div>
                      <h3 className="font-black text-black text-sm leading-snug">{r.title}</h3>
                      <p className="text-xs text-neutral-600 leading-relaxed">{r.why}</p>
                    </div>
                    <div className="pt-2 border-t border-neutral-200/80 text-xs font-bold text-emerald-800 flex items-center justify-between gap-2">
                      <span className="line-clamp-2">👉 {r.action}</span>
                      <div className="flex items-center gap-2 shrink-0">
                        {(r.category === 'content_gap' || r.category === 'repurpose') && (() => {
                          const linkedTrend =
                            r.category === 'content_gap'
                              ? trends.find((t) => `rec-gap-${t.id}` === r.id)
                              : null;
                          const qId = linkedTrend ? linkedTrend.id : r.id;
                          const qState = queueMap.get(qId);
                          const isQueued = qState?.status === 'queued';
                          const isDone = qState?.status === 'done';
                          return (
                            <button
                              type="button"
                              onClick={() =>
                                handleToggleQueueItem({
                                  id: qId,
                                  source_kind: linkedTrend ? 'trend_gap' : 'recommendation',
                                  topic: linkedTrend ? linkedTrend.topic : r.title,
                                  category_slug: linkedTrend?.category_slug || 'inteligencia-artificial',
                                  suggested_angle: linkedTrend?.suggested_angle || r.action,
                                  evidence: linkedTrend?.evidence || [],
                                  heat_score: linkedTrend?.heat_score,
                                  related_slug: r.related_slug || null,
                                  target_article: r.category !== 'repurpose',
                                  target_social: true,
                                  publish_mode: 'published',
                                })
                              }
                              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-black transition-colors ${
                                isQueued
                                  ? 'bg-emerald-500 text-black'
                                  : isDone
                                  ? 'bg-emerald-100 text-emerald-800 hover:bg-emerald-200'
                                  : 'bg-black text-white hover:bg-neutral-800'
                              }`}
                            >
                              {isQueued ? (
                                <>
                                  <CheckSquare className="w-3.5 h-3.5" />
                                  <span>Na fila run_daily</span>
                                </>
                              ) : isDone ? (
                                <>
                                  <CheckCircle className="w-3.5 h-3.5" />
                                  <span>Processado</span>
                                </>
                              ) : (
                                <>
                                  <Square className="w-3.5 h-3.5" />
                                  <span>Marcar p/ run_daily</span>
                                </>
                              )}
                            </button>
                          );
                        })()}
                        {r.related_slug && (
                          <Link
                            href={`/noticia/${r.related_slug}`}
                            target="_blank"
                            className="shrink-0 text-neutral-500 hover:text-black"
                            title="Ver matéria"
                          >
                            <ExternalLink className="w-4 h-4" />
                          </Link>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Saúde das Integrações */}
          <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
            <h2 className="text-lg font-black text-black">
              Saúde das Integrações & Fontes de Dados
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {Object.entries(state?.integration_health || {}).map(([key, h]) => {
                const badgeStyle =
                  h.status === 'connected'
                    ? 'bg-emerald-100 text-emerald-800 border-emerald-300'
                    : h.status === 'partial'
                    ? 'bg-amber-100 text-amber-900 border-amber-300'
                    : h.status === 'error'
                    ? 'bg-red-100 text-red-800 border-red-300'
                    : 'bg-neutral-100 text-neutral-700 border-neutral-300';
                return (
                  <div key={key} className="p-4 border border-neutral-200 rounded-xl space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-extrabold text-xs text-black">{h.label}</span>
                      <span className={`text-[10px] font-black uppercase px-2 py-0.5 rounded border ${badgeStyle}`}>
                        {h.status === 'connected'
                          ? 'Conectado'
                          : h.status === 'partial'
                          ? 'Parcial'
                          : h.status === 'error'
                          ? 'Erro'
                          : 'Opcional'}
                      </span>
                    </div>
                    <p className="text-xs text-neutral-600 leading-relaxed">{h.detail}</p>
                    {h.setup_hint && (
                      <div className="p-2 bg-neutral-950 text-emerald-300 rounded font-mono text-[11px] break-all">
                        {h.setup_hint}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {scanLog && (
            <div className="bg-neutral-950 text-neutral-200 rounded-xl p-4 font-mono text-xs whitespace-pre-wrap max-h-64 overflow-y-auto">
              {scanLog}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================== */}
      {/* ABA 1B: FILA DE PRODUÇÃO PARA O RUN_DAILY                             */}
      {/* ===================================================================== */}
      {activeTab === 'queue' && (
        <div className="space-y-6">
          <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div>
                <div className="text-xs font-black uppercase tracking-wider text-emerald-600 flex items-center gap-1.5">
                  <ListChecks className="w-4 h-4" />
                  <span>Fila Sincronizada com Supabase → run_daily.bat</span>
                </div>
                <h2 className="text-xl font-black text-black">
                  Oportunidades Marcadas para Produção Automática ({queuedCount} na fila)
                </h2>
                <p className="text-xs text-neutral-500 mt-0.5">
                  Marque qualquer Content Gap, recomendação ou post viral dos concorrentes. Quando o{' '}
                  <code className="font-mono bg-neutral-100 px-1 py-0.5 rounded">run_daily.bat</code> rodar no seu PC, ele gera os artigos no Ollama Gemma, hospeda a capa, publica no Supabase e envia para as redes sociais.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {productionQueue.some((q) => q.status === 'done') && (
                  <button
                    type="button"
                    onClick={handleClearDoneQueue}
                    className="px-3 py-2 text-xs font-bold bg-neutral-100 hover:bg-neutral-200 text-neutral-700 rounded-lg"
                  >
                    Limpar Concluídos
                  </button>
                )}
                {canRunLocalPython && queuedCount > 0 && (
                  <button
                    type="button"
                    onClick={() => triggerScan('process-queue')}
                    disabled={Boolean(runningScan)}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-black text-xs font-black uppercase rounded-lg disabled:opacity-50"
                  >
                    <Play className="w-3.5 h-3.5" />
                    <span>Processar Fila Agora ({queuedCount})</span>
                  </button>
                )}
              </div>
            </div>

            {!canRunLocalPython && queuedCount > 0 && (
              <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-950 font-medium">
                ☁️ <strong>Sincronizado na nuvem:</strong> você marcou <strong>{queuedCount}</strong> item(ns). Na próxima execução do{' '}
                <code className="font-mono bg-amber-100 px-1 py-0.5 rounded">run_daily.bat</code> (ou{' '}
                <code className="font-mono bg-amber-100 px-1 py-0.5 rounded">python main_intelligence.py process-queue</code>) no seu computador, eles serão baixados do Supabase e processados automaticamente.
              </div>
            )}

            {productionQueue.length === 0 ? (
              <div className="p-10 text-center bg-neutral-50 border border-dashed border-neutral-300 rounded-xl space-y-2">
                <div className="text-sm font-black text-neutral-700">
                  Nenhuma oportunidade marcada para o run_daily ainda
                </div>
                <p className="text-xs text-neutral-500 max-w-md mx-auto">
                  Vá em <strong>Visão Geral & Insights</strong> ou <strong>Concorrentes & Content Gaps</strong> e clique em{' '}
                  <strong>&ldquo;Marcar p/ run_daily&rdquo;</strong> nas pautas e vídeos virais que você quiser produzir.
                </p>
                <button
                  type="button"
                  onClick={() => setActiveTab('competitors')}
                  className="mt-2 inline-flex items-center gap-1.5 px-4 py-2 bg-black text-emerald-400 text-xs font-black uppercase rounded-lg"
                >
                  <Flame className="w-3.5 h-3.5" />
                  <span>Explorar Content Gaps & Virais</span>
                </button>
              </div>
            ) : (
              <div className="divide-y divide-neutral-200 border border-neutral-200 rounded-xl overflow-hidden">
                {productionQueue.map((item) => (
                  <div
                    key={item.id}
                    className={`p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 ${
                      item.status === 'done'
                        ? 'bg-emerald-50/40'
                        : item.status === 'error'
                        ? 'bg-red-50/40'
                        : 'bg-white'
                    }`}
                  >
                    <div className="space-y-1.5 flex-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                            item.status === 'queued'
                              ? 'bg-amber-400 text-black'
                              : item.status === 'done'
                              ? 'bg-emerald-500 text-black'
                              : item.status === 'error'
                              ? 'bg-red-500 text-white'
                              : 'bg-neutral-200 text-neutral-700'
                          }`}
                        >
                          {item.status === 'queued'
                            ? '⏳ Na fila p/ run_daily'
                            : item.status === 'done'
                            ? '✅ Processado'
                            : item.status === 'error'
                            ? '❌ Erro'
                            : '⚙️ Processando'}
                        </span>
                        <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 bg-neutral-100 text-neutral-600 rounded">
                          {item.source_kind === 'trend_gap'
                            ? 'Content Gap'
                            : item.source_kind === 'competitor_item'
                            ? 'Viral Concorrente'
                            : item.source_kind === 'quality_optimize'
                            ? 'Otimizar AdSense'
                            : 'Recomendação'}
                        </span>
                        <span className="text-[10px] font-mono uppercase text-neutral-500">
                          {item.category_slug}
                        </span>
                        {typeof item.heat_score === 'number' && (
                          <span className="text-[10px] font-mono font-black text-amber-700">
                            Heat {item.heat_score}
                          </span>
                        )}
                      </div>

                      <div className="font-black text-sm text-black">{item.topic}</div>
                      {item.suggested_angle && (
                        <p className="text-xs text-neutral-600 line-clamp-2">{item.suggested_angle}</p>
                      )}

                      {item.evidence?.length > 0 && (
                        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-neutral-500">
                          {item.evidence.slice(0, 2).map((ev, i) => (
                            <span key={i} className="truncate max-w-sm">
                              • <strong>{ev.source}:</strong>{' '}
                              {ev.url ? (
                                <a
                                  href={ev.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="hover:underline text-neutral-700"
                                >
                                  {ev.title}
                                </a>
                              ) : (
                                ev.title
                              )}
                            </span>
                          ))}
                        </div>
                      )}

                      {item.status === 'done' && item.result_slug && (
                        <div className="pt-1">
                          <Link
                            href={`/noticia/${item.result_slug}`}
                            target="_blank"
                            className="inline-flex items-center gap-1 text-xs font-black text-emerald-700 hover:underline"
                          >
                            <span>Ver matéria gerada (/noticia/{item.result_slug})</span>
                            <ExternalLink className="w-3.5 h-3.5" />
                          </Link>
                        </div>
                      )}

                      {item.status === 'error' && item.error_message && (
                        <div className="text-xs text-red-700 font-mono bg-red-100/70 px-2.5 py-1.5 rounded">
                          {item.error_message}
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {item.status === 'queued' && (
                        <>
                          {item.target_article && (
                            <select
                              value={item.publish_mode}
                              onChange={(e) =>
                                handleUpdateQueueItem(item.id, {
                                  publish_mode: e.target.value as 'published' | 'draft',
                                })
                              }
                              className="px-2.5 py-1.5 text-[11px] font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
                              title="Modo de publicação no portal"
                            >
                              <option value="published">🌐 Publicar direto</option>
                              <option value="draft">📝 Salvar Rascunho</option>
                            </select>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              handleUpdateQueueItem(item.id, {
                                target_social: !item.target_social,
                              })
                            }
                            className={`px-2.5 py-1.5 text-[11px] font-black rounded-lg border transition-colors ${
                              item.target_social
                                ? 'bg-pink-50 border-pink-300 text-pink-800'
                                : 'bg-neutral-50 border-neutral-300 text-neutral-500'
                            }`}
                            title="Também gerar e publicar vídeo social (IG/TikTok/YT Shorts)"
                          >
                            {item.target_social ? '🎬 + Vídeo Social' : 'Só Artigo'}
                          </button>
                        </>
                      )}

                      {item.status === 'error' && (
                        <button
                          type="button"
                          onClick={() => handleUpdateQueueItem(item.id, { reset_status: true })}
                          className="px-2.5 py-1.5 text-[11px] font-black bg-amber-400 hover:bg-amber-300 text-black rounded-lg"
                        >
                          Recolocar na fila
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => handleRemoveQueueItem(item.id)}
                        className="p-2 text-neutral-400 hover:text-red-600 rounded-lg hover:bg-red-50"
                        title="Remover da fila"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {scanLog && (
              <div className="bg-neutral-950 text-neutral-200 rounded-xl p-4 font-mono text-xs whitespace-pre-wrap max-h-64 overflow-y-auto">
                {scanLog}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* ABA 2: MÉTRICAS & REDES SOCIAIS                                       */}
      {/* ===================================================================== */}
      {activeTab === 'metrics' && (
        <div className="space-y-6">
          {/* Notas educativas inspiradas no Buzzfy, porém 100% desbloqueadas */}
          <div className="bg-neutral-950 text-white rounded-xl p-5 grid grid-cols-1 md:grid-cols-4 gap-4 border-l-4 border-emerald-500">
            <div>
              <div className="text-[11px] font-black uppercase text-emerald-400">
                Views-to-Reach (Rewatch)
              </div>
              <p className="text-xs text-neutral-300 mt-1">
                Views ÷ Contas Alcançadas. Acima de <strong>1.2×</strong> indica que o público está assistindo ao Reel mais de uma vez.
              </p>
            </div>
            <div>
              <div className="text-[11px] font-black uppercase text-emerald-400">
                Shares-to-Reach (Viralidade DM)
              </div>
              <p className="text-xs text-neutral-300 mt-1">
                Compartilhamentos ÷ Alcance. Envios por DM têm <strong>peso 3–5× maior</strong> no algoritmo para furar a bolha de não-seguidores.
              </p>
            </div>
            <div>
              <div className="text-[11px] font-black uppercase text-emerald-400">
                Saves-to-Reach (Evergreen)
              </div>
              <p className="text-xs text-neutral-300 mt-1">
                Salvamentos ÷ Alcance. Mede utilidade prática — notícias com alto save rendem excelentes <strong>Carrosséis 4:5</strong>.
              </p>
            </div>
            <div>
              <div className="text-[11px] font-black uppercase text-emerald-400">
                Watch-Through %
              </div>
              <p className="text-xs text-neutral-300 mt-1">
                Tempo médio assistido ÷ Duração do vídeo. Vídeos de <strong>18s–30s</strong> com retenção &gt;45% escalam mais rápido.
              </p>
            </div>
          </div>

          {/* Comparativo Fábrica Local vs Externo / Meta Muse */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-[11px] font-black uppercase text-emerald-800">
                  Origem: Fábrica Local (Portal → Redes)
                </div>
                <div className="text-2xl font-black text-emerald-950 mt-1">
                  {(originComparison.portal_local?.views || 0).toLocaleString('pt-BR')} views
                </div>
                <div className="text-xs text-emerald-800 font-semibold">
                  {originComparison.portal_local?.posts || 0} posts • média {originComparison.portal_local?.avg_views || 0} views/post • {originComparison.portal_local?.likes || 0} likes
                </div>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-emerald-500 text-black text-[10px] font-black uppercase shrink-0">
                Pipeline Local
              </span>
            </div>

            <div className="bg-indigo-50/70 border border-indigo-200 rounded-xl p-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-[11px] font-black uppercase text-indigo-800">
                  Origem: Externo / Meta Muse (IG &amp; TikTok)
                </div>
                <div className="text-2xl font-black text-indigo-950 mt-1">
                  {(originComparison.externo_muse?.views || 0).toLocaleString('pt-BR')} views
                </div>
                <div className="text-xs text-indigo-800 font-semibold">
                  {originComparison.externo_muse?.posts || 0} posts • média {originComparison.externo_muse?.avg_views || 0} views/post • {originComparison.externo_muse?.likes || 0} likes
                </div>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[10px] font-black uppercase shrink-0">
                Muse / Externo
              </span>
            </div>
          </div>

          {/* Tabela de Posts Sociais (@umfuturoproximonews) */}
          <div className="bg-white border border-neutral-200 rounded-xl overflow-hidden">
            <div className="p-4 border-b border-neutral-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-black text-black">
                  Performance Social — Instagram, TikTok, YouTube Shorts &amp; X
                </h2>
                <p className="text-xs text-neutral-500">
                  Métricas unificadas de posts da Fábrica Local e posts criados externamente (Meta Muse / avulsos).
                </p>
              </div>
              <select
                value={socialOriginFilter}
                onChange={(e) => setSocialOriginFilter(e.target.value as any)}
                className="px-3 py-1.5 text-xs font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
              >
                <option value="all">Todas origens ({socialPosts.length})</option>
                <option value="portal_local">Somente Fábrica Local ({originComparison.portal_local?.posts || 0})</option>
                <option value="externo_muse">Somente Externo / Muse ({originComparison.externo_muse?.posts || 0})</option>
              </select>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-neutral-100 border-b border-neutral-200 font-black uppercase text-neutral-600">
                  <tr>
                    <th className="px-4 py-3">Publicação</th>
                    <th className="px-3 py-3">Rede / Origem</th>
                    <th className="px-3 py-3 text-right">Views</th>
                    <th className="px-3 py-3 text-right">Alcance</th>
                    <th className="px-3 py-3 text-right">Likes / Cmts</th>
                    <th className="px-3 py-3 text-right">Saves / Shares</th>
                    <th className="px-3 py-3 text-right">Rewatch / WT%</th>
                    <th className="px-4 py-3">Diagnóstico / Repurpose</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-200">
                  {filteredSocialPosts.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-6 py-10 text-center text-neutral-400">
                        Nenhuma publicação social encontrada para este filtro.
                      </td>
                    </tr>
                  ) : (
                    filteredSocialPosts.map((p) => {
                      const origin = p.source_origin || (p.slug ? 'portal_local' : 'externo_muse');
                      return (
                      <tr key={`${p.platform}-${p.id}`} className="hover:bg-neutral-50">
                        <td className="px-4 py-3 max-w-xs">
                          <div className="font-bold text-black line-clamp-1">{p.title}</div>
                          <div className="text-[11px] text-neutral-400 flex items-center gap-2 mt-0.5">
                            {p.duration_seconds && <span>{p.duration_seconds}s</span>}
                            {p.published_at && (
                              <span>{new Date(p.published_at).toLocaleDateString('pt-BR')}</span>
                            )}
                            {p.permalink && (
                              <a
                                href={p.permalink}
                                target="_blank"
                                rel="noreferrer"
                                className="text-emerald-600 hover:underline inline-flex items-center gap-0.5"
                              >
                                Abrir <ExternalLink className="w-3 h-3" />
                              </a>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-3 space-y-1">
                          <div>
                            <span
                              className={`px-2 py-0.5 rounded font-black uppercase text-[10px] ${
                                p.platform === 'instagram'
                                  ? 'bg-pink-100 text-pink-800'
                                  : p.platform === 'youtube'
                                  ? 'bg-red-100 text-red-700'
                                  : p.platform === 'x'
                                  ? 'bg-neutral-200 text-black border border-neutral-400'
                                  : 'bg-neutral-900 text-white'
                              }`}
                            >
                              {p.platform === 'x' ? 'X' : p.platform}
                            </span>
                          </div>
                          <div>
                            <span
                              className={`px-1.5 py-0.5 rounded font-bold uppercase text-[9px] ${
                                origin === 'portal_local'
                                  ? 'bg-emerald-100 text-emerald-800'
                                  : 'bg-indigo-100 text-indigo-800'
                              }`}
                            >
                              {origin === 'portal_local' ? 'Fábrica Local' : 'Externo / Muse'}
                            </span>
                          </div>
                        </td>
                        <td className="px-3 py-3 text-right font-mono font-bold">
                          {p.views_count.toLocaleString('pt-BR')}
                        </td>
                        <td className="px-3 py-3 text-right font-mono">
                          {p.reach_count.toLocaleString('pt-BR')}
                        </td>
                        <td className="px-3 py-3 text-right font-mono">
                          {p.likes_count} / {p.comments_count}
                        </td>
                        <td className="px-3 py-3 text-right font-mono">
                          {p.saves_count} ({p.saves_to_reach_pct}%) / {p.shares_count} ({p.shares_to_reach_pct}%)
                        </td>
                        <td className="px-3 py-3 text-right font-mono">
                          {p.rewatch_ratio > 0 ? `${p.rewatch_ratio}×` : '—'} /{' '}
                          {p.watch_through_pct > 0 ? `${p.watch_through_pct}%` : '—'}
                        </td>
                        <td className="px-4 py-3 max-w-xs text-[11px] text-neutral-600">
                          {p.repurpose_suggestion || 'Performance equilibrada.'}
                        </td>
                      </tr>
                    );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Mapa de Horários (Timing Heatmap) */}
          {(state?.own_metrics?.timing_heatmap?.length || 0) > 0 && (
            <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
              <div>
                <h2 className="text-lg font-black text-black flex items-center gap-2">
                  <Clock className="w-5 h-5 text-emerald-600" />
                  <span>Mapa de Melhor Horário (Timing Reach & Tração)</span>
                </h2>
                <p className="text-xs text-neutral-500">
                  Índice relativo (0–100) calculado sobre o histórico das suas publicações por dia e turno.
                </p>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
                {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map((day) => {
                  const slots = (state?.own_metrics?.timing_heatmap || []).filter((h) => h.day === day);
                  return (
                    <div key={day} className="border border-neutral-200 rounded-lg p-2.5 space-y-1.5">
                      <div className="text-xs font-black text-center uppercase text-black border-b border-neutral-100 pb-1">
                        {day}
                      </div>
                      {slots.map((s) => (
                        <div
                          key={s.slot}
                          className={`p-1.5 rounded text-[10px] flex items-center justify-between ${
                            s.score >= 70
                              ? 'bg-emerald-500 text-black font-black'
                              : s.score >= 35
                              ? 'bg-emerald-100 text-emerald-900 font-bold'
                              : s.posts_count > 0
                              ? 'bg-neutral-100 text-neutral-700'
                              : 'bg-neutral-50 text-neutral-400'
                          }`}
                        >
                          <span className="truncate">{s.slot.split(' ')[0]}</span>
                          <span>{s.posts_count > 0 ? Math.round(s.score) : '—'}</span>
                        </div>
                      ))}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Inventário & Performance de Matérias do Portal */}
          <div className="bg-white border border-neutral-200 rounded-xl overflow-hidden">
            <div className="p-4 border-b border-neutral-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-black text-black">
                  Performance do Portal (Supabase + GA4 + Search Console)
                </h2>
                <p className="text-xs text-neutral-500">
                  Cruzamento por matéria: profundidade editorial, tráfego orgânico e distribuição nas redes.
                </p>
              </div>
              <div className="relative w-full sm:w-72">
                <Search className="w-4 h-4 text-neutral-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={portalSearch}
                  onChange={(e) => setPortalSearch(e.target.value)}
                  placeholder="Filtrar matéria..."
                  className="w-full pl-9 pr-3 py-2 text-xs bg-neutral-50 border border-neutral-300 rounded-lg"
                />
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-neutral-100 border-b border-neutral-200 font-black uppercase text-neutral-600">
                  <tr>
                    <th className="px-4 py-3">Matéria</th>
                    <th className="px-3 py-3 text-right">Palavras</th>
                    <th className="px-3 py-3 text-right">Views (GA4/Portal)</th>
                    <th className="px-3 py-3 text-right">GSC Cliques / Impr.</th>
                    <th className="px-3 py-3 text-right">Posição Google</th>
                    <th className="px-4 py-3 text-center">Distribuição Social</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-200">
                  {filteredPortalMetrics.map((a) => (
                    <tr key={a.id} className="hover:bg-neutral-50">
                      <td className="px-4 py-3 max-w-md">
                        <div className="flex items-center gap-1.5">
                          {a.is_original && a.word_count >= 800 && (
                            <span className="px-1.5 py-0.5 text-[9px] font-black uppercase bg-emerald-500 text-black rounded shrink-0">
                              AdSense 800w+
                            </span>
                          )}
                          <Link
                            href={`/noticia/${a.slug}`}
                            target="_blank"
                            className="font-bold text-black hover:text-emerald-700 line-clamp-1"
                          >
                            {a.title}
                          </Link>
                        </div>
                        <div className="text-[11px] text-neutral-400 font-mono">
                          {a.category_name} • {a.status}
                        </div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-semibold">
                        {a.word_count}
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-bold">
                        {a.views_count.toLocaleString('pt-BR')}
                      </td>
                      <td className="px-3 py-3 text-right font-mono">
                        {(a.gsc_clicks || 0).toLocaleString('pt-BR')} /{' '}
                        {(a.gsc_impressions || 0).toLocaleString('pt-BR')}
                      </td>
                      <td className="px-3 py-3 text-right font-mono">
                        {a.gsc_position ? `${a.gsc_position}º` : '—'}
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className="inline-flex items-center gap-1.5">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-black ${
                              a.has_instagram ? 'bg-pink-100 text-pink-800' : 'bg-neutral-100 text-neutral-400'
                            }`}
                          >
                            IG
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-black ${
                              a.has_tiktok ? 'bg-neutral-900 text-white' : 'bg-neutral-100 text-neutral-400'
                            }`}
                          >
                            TT
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-black ${
                              a.has_youtube ? 'bg-red-100 text-red-700' : 'bg-neutral-100 text-neutral-400'
                            }`}
                          >
                            YT
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-black ${
                              a.has_x ? 'bg-black text-white' : 'bg-neutral-100 text-neutral-400'
                            }`}
                          >
                            X
                          </span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* ABA 3: CONCORRENTES & CONTENT GAPS                                    */}
      {/* ===================================================================== */}
      {activeTab === 'competitors' && (
        <div className="space-y-6">
          {/* Radar de Content Gaps & Google Trends */}
          <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <div className="text-xs font-black uppercase tracking-wider text-amber-600 flex items-center gap-1.5">
                  <Flame className="w-4 h-4" />
                  <span>Detector Zero-Token de Pautas Quentes & Content Gaps</span>
                </div>
                <h2 className="text-xl font-black text-black">
                  O que está bombando nos concorrentes e no Google Trends agora
                </h2>
              </div>
              <div className="text-xs font-mono text-neutral-500">
                Mediana de vídeo no nicho:{' '}
                <strong>
                  {(state?.benchmark_summary?.video_median_views || 0).toLocaleString('pt-BR')} views
                </strong>
              </div>
            </div>

            {trends.length === 0 ? (
              <div className="p-8 text-center text-sm text-neutral-400 bg-neutral-50 rounded-xl">
                Nenhum tópico coletado ainda. Clique em <strong>Atualizar Tudo Local (0 Tokens)</strong> para varrer os concorrentes.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {trends.slice(0, 30).map((t) => {
                  const qState = queueMap.get(t.id);
                  const isQueued = qState?.status === 'queued';
                  const isDone = qState?.status === 'done';
                  return (
                  <div
                    key={t.id}
                    className={`p-4 rounded-xl border flex flex-col justify-between gap-3 ${
                      isQueued
                        ? 'bg-emerald-50/70 border-emerald-400 ring-1 ring-emerald-400/50'
                        : t.already_covered
                        ? 'bg-neutral-50 border-neutral-200'
                        : 'bg-amber-50/40 border-amber-300'
                    }`}
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`text-[10px] font-black uppercase px-2 py-0.5 rounded ${
                            !t.already_covered
                              ? 'bg-amber-500 text-black'
                              : 'bg-emerald-100 text-emerald-800'
                          }`}
                        >
                          {!t.already_covered ? '🔥 Content Gap (Inédito)' : '✅ Já Coberto'}
                        </span>
                        <span className="text-xs font-mono font-black text-neutral-700">
                          Heat {t.heat_score}
                        </span>
                      </div>
                      <h3 className="text-base font-black text-black">{t.topic}</h3>
                      <p className="text-xs text-neutral-600 leading-relaxed">{t.suggested_angle}</p>
                      <div className="space-y-1 pt-1">
                        {(t.evidence || []).slice(0, 2).map((ev, idx) => (
                          <div key={idx} className="text-[11px] text-neutral-500 line-clamp-1">
                            • <strong>{ev.source}:</strong>{' '}
                            {ev.url ? (
                              <a
                                href={ev.url}
                                target="_blank"
                                rel="noreferrer"
                                className="hover:underline text-neutral-700"
                              >
                                {ev.title}
                              </a>
                            ) : (
                              ev.title
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                    <div className="pt-2 border-t border-neutral-200/70 flex items-center justify-between gap-2 text-[11px] font-bold">
                      <span className="text-neutral-500 uppercase truncate">{t.category_slug}</span>
                      {t.matching_article_slug ? (
                        <Link
                          href={`/noticia/${t.matching_article_slug}`}
                          target="_blank"
                          className="text-emerald-700 hover:underline shrink-0"
                        >
                          Ver nossa matéria →
                        </Link>
                      ) : (
                        <button
                          type="button"
                          onClick={() =>
                            handleToggleQueueItem({
                              id: t.id,
                              source_kind: 'trend_gap',
                              topic: t.topic,
                              category_slug: t.category_slug || 'inteligencia-artificial',
                              suggested_angle: t.suggested_angle,
                              evidence: t.evidence || [],
                              heat_score: t.heat_score,
                              target_article: true,
                              target_social: true,
                              publish_mode: 'published',
                            })
                          }
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-black transition-colors shrink-0 ${
                            isQueued
                              ? 'bg-emerald-500 text-black'
                              : isDone
                              ? 'bg-emerald-100 text-emerald-800 hover:bg-emerald-200'
                              : 'bg-black text-white hover:bg-neutral-800'
                          }`}
                        >
                          {isQueued ? (
                            <>
                              <CheckSquare className="w-3.5 h-3.5" />
                              <span>Na fila run_daily</span>
                            </>
                          ) : isDone ? (
                            <>
                              <CheckCircle className="w-3.5 h-3.5" />
                              <span>Processado</span>
                            </>
                          ) : (
                            <>
                              <Square className="w-3.5 h-3.5" />
                              <span>Marcar p/ run_daily</span>
                            </>
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Feed Comparativo de Posts dos Concorrentes */}
          <div className="bg-white border border-neutral-200 rounded-xl overflow-hidden">
            <div className="p-4 border-b border-neutral-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-black text-black">
                  Publicações Recentes & Virais dos Concorrentes ({filteredCompItems.length})
                </h2>
                <p className="text-xs text-neutral-500">
                  Normalizadas por percentil (P90+ indica performance no topo de 10% da categoria).
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  value={compCatFilter}
                  onChange={(e) => setCompCatFilter(e.target.value)}
                  className="px-3 py-1.5 text-xs font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
                >
                  <option value="all">Todas editorias</option>
                  <option value="inteligencia-artificial">Inteligência Artificial</option>
                  <option value="robos-humanoides">Robôs Humanoides</option>
                  <option value="saude-biotec">Saúde & Biotec</option>
                  <option value="exploracao-espacial">Exploração Espacial</option>
                </select>
                <select
                  value={compPlatFilter}
                  onChange={(e) => setCompPlatFilter(e.target.value)}
                  className="px-3 py-1.5 text-xs font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
                >
                  <option value="all">Todas plataformas</option>
                  <option value="portal">Portais (RSS/Sitemap)</option>
                  <option value="youtube">YouTube / Shorts</option>
                  <option value="tiktok">TikTok</option>
                  <option value="instagram">Instagram</option>
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-neutral-100 border-b border-neutral-200 font-black uppercase text-neutral-600">
                  <tr>
                    <th className="px-4 py-3">Concorrente</th>
                    <th className="px-4 py-3">Título / Pauta</th>
                    <th className="px-3 py-3">Formato</th>
                    <th className="px-3 py-3 text-right">Views Públicas</th>
                    <th className="px-3 py-3 text-right">Likes / ER%</th>
                    <th className="px-3 py-3 text-right">Benchmark</th>
                    <th className="px-4 py-3 text-center">run_daily</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-200">
                  {filteredCompItems.slice(0, 60).map((it) => {
                    const compItemId = `comp-item-${it.url.replace(/[^a-zA-Z0-9]/g, '').slice(-28)}`;
                    const qState = queueMap.get(compItemId);
                    const isQueued = qState?.status === 'queued';
                    const isDone = qState?.status === 'done';
                    return (
                    <tr key={it.url} className={`hover:bg-neutral-50 ${isQueued ? 'bg-emerald-50/50' : ''}`}>
                      <td className="px-4 py-3 whitespace-nowrap font-bold text-neutral-800">
                        <div>{it.competitor_name}</div>
                        <div className="text-[10px] uppercase text-neutral-400">{it.platform}</div>
                      </td>
                      <td className="px-4 py-3 max-w-md">
                        <a
                          href={it.url}
                          target="_blank"
                          rel="noreferrer"
                          className="font-bold text-black hover:text-emerald-700 line-clamp-1"
                        >
                          {it.title}
                        </a>
                        {it.keywords?.length > 0 && (
                          <div className="flex flex-wrap gap-1 mt-1">
                            {it.keywords.slice(0, 4).map((kw) => (
                              <span
                                key={kw}
                                className="px-1.5 py-0.5 bg-neutral-100 text-neutral-600 rounded text-[10px]"
                              >
                                {kw}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap uppercase font-mono text-[11px]">
                        {it.content_type}
                        {it.duration_seconds ? ` (${it.duration_seconds}s)` : ''}
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-bold">
                        {it.views_count > 0 ? it.views_count.toLocaleString('pt-BR') : '—'}
                      </td>
                      <td className="px-3 py-3 text-right font-mono">
                        {it.likes_count > 0 ? `${it.likes_count.toLocaleString('pt-BR')} (${it.engagement_rate}%)` : '—'}
                      </td>
                      <td className="px-3 py-3 text-right whitespace-nowrap">
                        <span
                          className={`px-2 py-0.5 rounded font-mono font-black text-[11px] ${
                            it.benchmark_percentile >= 85
                              ? 'bg-emerald-500 text-black'
                              : it.benchmark_percentile >= 60
                              ? 'bg-emerald-50 text-emerald-800'
                              : 'bg-neutral-100 text-neutral-600'
                          }`}
                        >
                          P{Math.round(it.benchmark_percentile)}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-center whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() =>
                            handleToggleQueueItem({
                              id: compItemId,
                              source_kind: 'competitor_item',
                              topic: it.title,
                              category_slug: it.category_slug || 'inteligencia-artificial',
                              suggested_angle: `Cobertura em português inspirada no destaque de ${it.competitor_name} (${it.platform}): ${it.title}.`,
                              evidence: [
                                {
                                  source: it.competitor_name,
                                  title: it.title,
                                  url: it.url,
                                  views: it.views_count,
                                },
                              ],
                              heat_score: Math.round(it.benchmark_percentile),
                              target_article: true,
                              target_social: true,
                              publish_mode: 'published',
                            })
                          }
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-black transition-colors ${
                            isQueued
                              ? 'bg-emerald-500 text-black'
                              : isDone
                              ? 'bg-emerald-100 text-emerald-800 hover:bg-emerald-200'
                              : 'bg-neutral-900 text-white hover:bg-neutral-700'
                          }`}
                        >
                          {isQueued ? (
                            <>
                              <CheckSquare className="w-3.5 h-3.5" />
                              <span>Na fila</span>
                            </>
                          ) : isDone ? (
                            <>
                              <CheckCircle className="w-3.5 h-3.5" />
                              <span>Feito</span>
                            </>
                          ) : (
                            <>
                              <Square className="w-3.5 h-3.5" />
                              <span>Marcar</span>
                            </>
                          )}
                        </button>
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Cadastro e Gestão de Concorrentes Monitorados */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <form
              onSubmit={handleAddCompetitor}
              className="bg-neutral-950 text-white rounded-xl p-6 space-y-4"
            >
              <div className="text-xs font-black uppercase tracking-wider text-emerald-400">
                Adicionar ao Radar
              </div>
              <h3 className="text-lg font-black">Novo Concorrente / Referência</h3>
              <div>
                <label className="block text-[11px] font-bold uppercase text-neutral-400 mb-1">
                  Nome do Portal ou Canal
                </label>
                <input
                  type="text"
                  required
                  value={newCompName}
                  onChange={(e) => setNewCompName(e.target.value)}
                  placeholder="Ex.: Canal Tech / Figure AI"
                  className="w-full px-3 py-2 bg-neutral-900 border border-neutral-700 rounded-lg text-xs text-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-bold uppercase text-neutral-400 mb-1">
                    Plataforma
                  </label>
                  <select
                    value={newCompPlatform}
                    onChange={(e) => setNewCompPlatform(e.target.value as any)}
                    className="w-full px-3 py-2 bg-neutral-900 border border-neutral-700 rounded-lg text-xs text-white"
                  >
                    <option value="portal">Portal / Blog</option>
                    <option value="youtube">YouTube / Shorts</option>
                    <option value="tiktok">TikTok Público</option>
                    <option value="instagram">Instagram</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-bold uppercase text-neutral-400 mb-1">
                    Categoria
                  </label>
                  <select
                    value={newCompCategory}
                    onChange={(e) => setNewCompCategory(e.target.value)}
                    className="w-full px-3 py-2 bg-neutral-900 border border-neutral-700 rounded-lg text-xs text-white"
                  >
                    <option value="inteligencia-artificial">IA</option>
                    <option value="robos-humanoides">Robôs Humanoides</option>
                    <option value="saude-biotec">Saúde & Biotec</option>
                    <option value="exploracao-espacial">Exploração Espacial</option>
                    <option value="startups-futuro">Startups & Futuro</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-neutral-400 mb-1">
                  URL do Canal / Perfil / Site
                </label>
                <input
                  type="url"
                  required
                  value={newCompUrl}
                  onChange={(e) => setNewCompUrl(e.target.value)}
                  placeholder="https://www.youtube.com/@Canal/videos"
                  className="w-full px-3 py-2 bg-neutral-900 border border-neutral-700 rounded-lg text-xs text-white"
                />
              </div>
              {newCompPlatform === 'portal' && (
                <div>
                  <label className="block text-[11px] font-bold uppercase text-neutral-400 mb-1">
                    URL do Feed RSS (opcional — auto-detecta Sitemap se vazio)
                  </label>
                  <input
                    type="url"
                    value={newCompFeed}
                    onChange={(e) => setNewCompFeed(e.target.value)}
                    placeholder="https://site.com/feed/"
                    className="w-full px-3 py-2 bg-neutral-900 border border-neutral-700 rounded-lg text-xs text-white"
                  />
                </div>
              )}
              <button
                type="submit"
                className="w-full py-2.5 bg-emerald-500 hover:bg-emerald-400 text-black font-extrabold text-xs uppercase rounded-lg flex items-center justify-center gap-1.5"
              >
                <Plus className="w-4 h-4" />
                <span>Salvar Concorrente</span>
              </button>
            </form>

            <div className="lg:col-span-2 bg-white border border-neutral-200 rounded-xl p-6 space-y-3">
              <h3 className="text-lg font-black text-black">
                Fontes Monitoradas ({competitors.length})
              </h3>
              <div className="divide-y divide-neutral-200 max-h-96 overflow-y-auto">
                {competitors.map((c) => (
                  <div key={c.id} className="py-3 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded bg-neutral-100 text-neutral-700">
                          {c.platform}
                        </span>
                        <span className="font-bold text-sm text-black truncate">{c.name}</span>
                      </div>
                      <div className="text-xs text-neutral-400 font-mono truncate">
                        {c.handle_or_url}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        onClick={() => handleCompetitorAction('toggle_competitor', c.id)}
                        className={`px-2.5 py-1 rounded text-[11px] font-bold ${
                          c.is_active
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-neutral-200 text-neutral-600'
                        }`}
                      >
                        {c.is_active ? 'Ativo' : 'Pausado'}
                      </button>
                      <button
                        onClick={() => handleCompetitorAction('delete_competitor', c.id)}
                        className="p-1.5 text-neutral-400 hover:text-red-600"
                        title="Remover"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* ABA 4: QUALITY GATE & PONTUAÇÃO VIRAL (11 SINAIS)                     */}
      {/* ===================================================================== */}
      {activeTab === 'quality' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Coluna Esquerda: Lista de Auditorias */}
          <div className="lg:col-span-5 bg-white border border-neutral-200 rounded-xl overflow-hidden flex flex-col max-h-[780px]">
            <div className="p-4 border-b border-neutral-200 space-y-3">
              <h2 className="text-base font-black text-black">
                Fila do Quality Gate ({filteredAudits.length})
              </h2>
              <div className="flex gap-2">
                <select
                  value={qualityTypeFilter}
                  onChange={(e) => setQualityTypeFilter(e.target.value as any)}
                  className="flex-1 px-2.5 py-1.5 text-xs font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
                >
                  <option value="all">Todos formatos</option>
                  <option value="reel">🎬 Reels / TikTok 9:16</option>
                  <option value="article">📰 Artigos do Portal</option>
                </select>
                <select
                  value={qualityGateFilter}
                  onChange={(e) => setQualityGateFilter(e.target.value)}
                  className="flex-1 px-2.5 py-1.5 text-xs font-bold bg-neutral-50 border border-neutral-300 rounded-lg"
                >
                  <option value="all"> todas as notas</option>
                  <option value="excellent">Excelente (90+)</option>
                  <option value="approvable">Aprovável (80–89)</option>
                  <option value="needs_review">Revisão (70–79)</option>
                  <option value="blocked">Bloqueado (&lt;70)</option>
                </select>
              </div>
            </div>

            <div className="divide-y divide-neutral-200 overflow-y-auto flex-1">
              {filteredAudits.map((a) => {
                const selected =
                  selectedAudit?.slug === a.slug &&
                  selectedAudit?.content_type === a.content_type;
                return (
                  <button
                    key={`${a.content_type}-${a.slug}`}
                    type="button"
                    onClick={() => setSelectedAudit(a)}
                    className={`w-full text-left p-4 transition-colors flex items-start justify-between gap-3 ${
                      selected ? 'bg-emerald-50/80 border-l-4 border-emerald-500' : 'hover:bg-neutral-50'
                    }`}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`text-[10px] font-black uppercase px-1.5 py-0.5 rounded ${
                            a.content_type === 'reel'
                              ? 'bg-neutral-900 text-emerald-400'
                              : 'bg-neutral-200 text-neutral-800'
                          }`}
                        >
                          {a.content_type === 'reel' ? 'REEL 9:16' : 'ARTIGO'}
                        </span>
                        <span className="text-[10px] font-mono text-neutral-400">
                          #{a.version_hash.slice(0, 7)}
                        </span>
                      </div>
                      <div className="font-bold text-xs text-black line-clamp-2">{a.title}</div>
                    </div>
                    <div className="text-right shrink-0">
                      <div
                        className={`text-sm font-black px-2 py-0.5 rounded ${
                          a.quality_score >= 90
                            ? 'bg-emerald-500 text-black'
                            : a.quality_score >= 80
                            ? 'bg-emerald-100 text-emerald-900'
                            : a.quality_score >= 70
                            ? 'bg-amber-100 text-amber-900'
                            : 'bg-red-100 text-red-800'
                        }`}
                      >
                        {a.quality_score}
                      </div>
                      <div className="text-[10px] font-mono text-neutral-500 mt-0.5">
                        Viral {a.virality_score}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Coluna Direita: Diagnóstico Completo + 11 Sinais de Viralidade */}
          <div className="lg:col-span-7 bg-white border border-neutral-200 rounded-xl p-6 space-y-6">
            {!selectedAudit ? (
              <div className="py-20 text-center text-sm text-neutral-400">
                Selecione um artigo ou Reel à esquerda para inspecionar os 11 sinais de viralidade e métricas técnicas.
              </div>
            ) : (
              <>
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-neutral-200 pb-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-black uppercase text-emerald-600">
                        {selectedAudit.content_type === 'reel'
                          ? 'Auditoria Audiovisual (FFmpeg + OpenCV)'
                          : 'Auditoria Editorial & SEO (Flesch pt-BR)'}
                      </span>
                      {selectedAudit.content_type === 'article' && selectedAudit.article_status && (
                        <span
                          className={`px-1.5 py-0.5 text-[10px] font-black uppercase rounded ${
                            selectedAudit.article_status === 'published'
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-neutral-200 text-neutral-700'
                          }`}
                        >
                          {selectedAudit.article_status === 'published' ? 'Publicado' : selectedAudit.article_status}
                        </span>
                      )}
                      <span className="text-xs font-mono text-neutral-400">
                        Hash #{selectedAudit.version_hash}
                      </span>
                    </div>
                    <h2 className="text-xl font-black text-black leading-snug">
                      {selectedAudit.title}
                    </h2>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {selectedAudit.content_type === 'article' && (() => {
                      const optId = `opt-${selectedAudit.slug}`;
                      const qOpt = queueMap.get(optId);
                      const isOptQueued = qOpt?.status === 'queued';
                      const isOptDone = qOpt?.status === 'done';
                      return (
                        <button
                          type="button"
                          onClick={() =>
                            handleToggleQueueItem({
                              id: optId,
                              source_kind: 'quality_optimize',
                              topic: selectedAudit.title,
                              category_slug: selectedAudit.category_slug || 'inteligencia-artificial',
                              suggested_angle:
                                (selectedAudit.recommendations || []).join(' | ') ||
                                'Otimizar artigo para padrão AdSense (850+ palavras, 3 H2s, zero clichês).',
                              evidence: [],
                              findings: selectedAudit.findings || [],
                              related_slug: selectedAudit.slug,
                              target_article: true,
                              target_social: false,
                              publish_mode: selectedAudit.article_status === 'published' ? 'published' : 'draft',
                            })
                          }
                          className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-extrabold uppercase transition-colors ${
                            isOptQueued
                              ? 'bg-amber-400 text-black'
                              : isOptDone
                              ? 'bg-emerald-100 text-emerald-800 hover:bg-emerald-200'
                              : 'bg-black text-emerald-400 hover:bg-neutral-800'
                          }`}
                        >
                          {isOptQueued ? (
                            <>
                              <CheckSquare className="w-3.5 h-3.5" />
                              <span>Na fila AdSense</span>
                            </>
                          ) : isOptDone ? (
                            <>
                              <CheckCircle className="w-3.5 h-3.5" />
                              <span>Otimizado</span>
                            </>
                          ) : (
                            <>
                              <Zap className="w-3.5 h-3.5" />
                              <span>Otimizar p/ AdSense</span>
                            </>
                          )}
                        </button>
                      );
                    })()}
                    <button
                      onClick={() => handleAuditDecision(selectedAudit, 'approved')}
                      className={`px-3.5 py-2 rounded-lg text-xs font-extrabold uppercase ${
                        selectedAudit.human_approval_status === 'approved'
                          ? 'bg-emerald-600 text-white'
                          : 'bg-emerald-500 hover:bg-emerald-400 text-black'
                      }`}
                    >
                      {selectedAudit.human_approval_status === 'approved'
                        ? '✓ Versão Aprovada'
                        : 'Aprovar Versão'}
                    </button>
                    <button
                      onClick={() => handleAuditDecision(selectedAudit, 'revision_requested')}
                      className="px-3 py-2 rounded-lg text-xs font-bold uppercase bg-neutral-100 hover:bg-amber-100 text-neutral-800"
                    >
                      Pedir Ajuste
                    </button>
                  </div>
                </div>

                {/* Placar Quádruplo */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="p-3.5 rounded-xl bg-neutral-950 text-white">
                    <div className="text-[10px] font-bold uppercase text-emerald-400">
                      Quality Score
                    </div>
                    <div className="text-2xl font-black mt-1">{selectedAudit.quality_score}</div>
                  </div>
                  <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200">
                    <div className="text-[10px] font-bold uppercase text-emerald-800">
                      Pontuação Viral
                    </div>
                    <div className="text-2xl font-black text-emerald-900 mt-1">
                      {selectedAudit.virality_score}
                    </div>
                  </div>
                  <div className="p-3.5 rounded-xl bg-neutral-50 border border-neutral-200">
                    <div className="text-[10px] font-bold uppercase text-neutral-500">
                      Editorial / Hook
                    </div>
                    <div className="text-2xl font-black text-black mt-1">
                      {selectedAudit.editorial_score}
                    </div>
                  </div>
                  <div className="p-3.5 rounded-xl bg-neutral-50 border border-neutral-200">
                    <div className="text-[10px] font-bold uppercase text-neutral-500">
                      {selectedAudit.content_type === 'reel' ? 'Áudio & Vídeo' : 'SEO & Leitura'}
                    </div>
                    <div className="text-2xl font-black text-black mt-1">
                      {selectedAudit.content_type === 'reel'
                        ? selectedAudit.audio_video_score
                        : selectedAudit.seo_score}
                    </div>
                  </div>
                </div>

                {/* Hard Blocks */}
                {selectedAudit.hard_blocks?.length > 0 && (
                  <div className="p-4 bg-red-50 border border-red-300 rounded-xl space-y-1">
                    <div className="text-xs font-black uppercase text-red-800">
                      Bloqueios do Quality Gate
                    </div>
                    {selectedAudit.hard_blocks.map((b, idx) => (
                      <div key={idx} className="text-xs text-red-700 font-semibold">
                        • {b}
                      </div>
                    ))}
                  </div>
                )}

                {/* Sinais de Viralidade (0..10) */}
                <div className="space-y-3">
                  <h3 className="text-sm font-black uppercase tracking-wider text-black">
                    Sinais de Viralidade & Retenção (0 a 10)
                  </h3>
                  <div className="space-y-2.5">
                    {(selectedAudit.virality_signals || []).map((sig) => (
                      <div key={sig.id} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-bold text-black">{sig.label}</span>
                          <span className="font-mono font-black text-emerald-700">
                            {sig.score}/10
                          </span>
                        </div>
                        <div className="w-full h-2 bg-neutral-100 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              sig.score >= 8
                                ? 'bg-emerald-500'
                                : sig.score >= 6.5
                                ? 'bg-amber-400'
                                : 'bg-red-500'
                            }`}
                            style={{ width: `${Math.min(100, sig.score * 10)}%` }}
                          />
                        </div>
                        <div className="text-[11px] text-neutral-500">{sig.note}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Telemetria Técnica Zero-Token */}
                <div className="p-4 bg-neutral-50 border border-neutral-200 rounded-xl space-y-2">
                  <div className="text-xs font-black uppercase text-neutral-600 flex items-center gap-1.5">
                    <Volume2 className="w-4 h-4 text-emerald-600" />
                    <span>Telemetria Técnica Medida Localmente</span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs font-mono">
                    {Object.entries(selectedAudit.technical_metrics || {}).map(([k, v]) => (
                      <div key={k} className="bg-white p-2 rounded border border-neutral-200">
                        <div className="text-[10px] text-neutral-400">{k}</div>
                        <div className="font-bold text-black truncate">{String(v ?? '—')}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Recomendações de Melhoria */}
                {selectedAudit.recommendations?.length > 0 && (
                  <div className="p-4 bg-emerald-50/60 border border-emerald-200 rounded-xl space-y-1.5">
                    <div className="text-xs font-black uppercase text-emerald-900">
                      Recomendações Acionáveis
                    </div>
                    {selectedAudit.recommendations.map((rec, idx) => (
                      <div key={idx} className="text-xs text-emerald-950 font-medium">
                        👉 {rec}
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* ABA 5: AUTOMAÇÃO LOCAL & SQL                                          */}
      {/* ===================================================================== */}
      {activeTab === 'setup' && (
        <div className="space-y-6">
          <div className="bg-neutral-950 text-white rounded-xl p-6 space-y-4">
            <div className="text-xs font-black uppercase tracking-wider text-emerald-400">
              Operação Local Zero-Token (Sem Custo de API / Sem Consumo de Créditos)
            </div>
            <h2 className="text-xl font-black">
              Como funciona a sincronização entre sua máquina e este Painel
            </h2>
            <p className="text-xs text-neutral-300 leading-relaxed max-w-3xl">
              Todos os coletores pesados (FFmpeg LUFS, OpenCV, yt-dlp, Trafilatura, YAKE, Google Trends e APIs OAuth) rodam no seu PC via{' '}
              <code className="text-emerald-300">main_intelligence.py</code> (ou duplo-clique em{' '}
              <code className="text-emerald-300">run_intelligence.bat</code>) e enviam o resumo estruturado para o Supabase, deixando tudo visível imediatamente tanto em{' '}
              <code>localhost:3000/futuroadmin/inteligencia</code> quanto na Vercel!
            </p>

            <div className="bg-neutral-900 border border-neutral-800 rounded-lg p-4 font-mono text-xs space-y-2 text-emerald-300">
              <div className="text-neutral-400"># 1. Ciclo completo (Métricas + Concorrentes + Quality Gate + Trends):</div>
              <div className="text-white font-bold">python main_intelligence.py run</div>
              <div className="text-neutral-400 pt-2"># 2. Opcional — usar também seu Ollama local (Gemma 4:12b) para sugerir novos ganchos:</div>
              <div className="text-white font-bold">python main_intelligence.py run --with-ollama</div>
              <div className="text-neutral-400 pt-2"># 3. Conectar Google Analytics 4 + Search Console gratuitamente (1 vez):</div>
              <div className="text-white font-bold">python main_intelligence.py auth-google --ga4-property-id SEU_PROPERTY_ID</div>
            </div>
          </div>

          <div className="bg-white border border-neutral-200 rounded-xl p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-black text-black">
                  Tabelas Relacionais Dedicadas no Supabase (Opcional / Recomendado para Longo Prazo)
                </h3>
                <p className="text-xs text-neutral-500">
                  Status atual:{' '}
                  <strong>
                    {state?.DedicatedTablesReady
                      ? '✅ Tabelas dedicadas public.intelligence_* ativas!'
                      : '🟡 Operando via Cloud Bridge (public.sync_logs) — 100% funcional! Cole o SQL abaixo no SQL Editor do Supabase quando quiser ativar também o histórico relacional dedicado.'}
                  </strong>
                </p>
              </div>
              <button
                onClick={loadSqlMigration}
                className="px-4 py-2 bg-black hover:bg-emerald-600 text-white text-xs font-extrabold uppercase rounded-lg shrink-0"
              >
                {sqlText ? 'Recarregar SQL' : 'Exibir SQL Aditivo'}
              </button>
            </div>

            {sqlText && (
              <div className="space-y-2">
                <div className="flex justify-end">
                  <button
                    onClick={() => copyText(sqlText, 'SQL copiado! Cole no SQL Editor do Supabase e clique em Run.')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-500 text-black text-xs font-extrabold uppercase rounded-lg"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>Copiar SQL</span>
                  </button>
                </div>
                <pre className="p-4 bg-neutral-950 text-emerald-300 rounded-xl text-[11px] font-mono overflow-x-auto max-h-96">
                  {sqlText}
                </pre>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
