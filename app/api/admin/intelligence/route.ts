import { NextResponse } from 'next/server';
import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import { execFile } from 'child_process';
import { promisify } from 'util';
import { getAdminSession } from '@/lib/admin-auth';
import { supabaseAdmin } from '@/lib/supabase';
import { hydrateArticle } from '@/lib/article-meta';
import { Article } from '@/lib/types';
import {
  IntelligenceCompetitor,
  IntelligenceHubState,
  ProductionQueueItem,
} from '@/lib/intelligence-types';

const execFileAsync = promisify(execFile);
const SYNC_LOG_SOURCE = 'intelligence_hub_state';
const LOCAL_STATE_PATH = path.join(process.cwd(), 'data', 'intelligence', 'state.json');
const SQL_SCHEMA_PATH = path.join(process.cwd(), 'supabase', 'schema_intelligence.sql');

function isLocalEnvironment(): boolean {
  return process.env.VERCEL !== '1' && process.env.NODE_ENV !== 'production';
}

function readLocalStateFile(): IntelligenceHubState | null {
  try {
    if (fs.existsSync(LOCAL_STATE_PATH)) {
      const raw = fs.readFileSync(LOCAL_STATE_PATH, 'utf8');
      return JSON.parse(raw) as IntelligenceHubState;
    }
  } catch (err) {
    console.warn('readLocalStateFile warning:', err);
  }
  return null;
}

function writeLocalStateFileIfPossible(state: IntelligenceHubState) {
  if (!isLocalEnvironment()) return;
  try {
    const dir = path.dirname(LOCAL_STATE_PATH);
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(LOCAL_STATE_PATH, JSON.stringify(state, null, 2), 'utf8');
  } catch (err) {
    console.warn('writeLocalStateFileIfPossible warning:', err);
  }
}

async function readCloudBridgeState(): Promise<{
  id?: string;
  state: IntelligenceHubState | null;
}> {
  try {
    const { data, error } = await supabaseAdmin
      .from('sync_logs')
      .select('id, details, started_at')
      .eq('source', SYNC_LOG_SOURCE)
      .order('started_at', { ascending: false })
      .limit(1);

    if (!error && data && data.length > 0 && data[0].details) {
      return {
        id: data[0].id,
        state: data[0].details as IntelligenceHubState,
      };
    }
  } catch (err) {
    console.warn('readCloudBridgeState warning:', err);
  }
  return { state: null };
}

async function saveCloudBridgeState(state: IntelligenceHubState) {
  state.updated_at = new Date().toISOString();
  writeLocalStateFileIfPossible(state);

  const existing = await readCloudBridgeState();
  const now = state.updated_at;
  const payload = {
    source: SYNC_LOG_SOURCE,
    started_at: now,
    finished_at: now,
    status: 'completed',
    total_read: state.competitor_items?.length || 0,
    total_published: state.quality_audits?.length || 0,
    errors_count: 0,
    details: state,
  };

  if (existing.id) {
    await supabaseAdmin.from('sync_logs').update(payload).eq('id', existing.id);
  } else {
    await supabaseAdmin.from('sync_logs').insert([payload]);
  }
}

async function buildFallbackLiveState(): Promise<IntelligenceHubState> {
  const { data } = await supabaseAdmin
    .from('articles')
    .select('*')
    .order('published_at', { ascending: false })
    .range(0, 399);

  const articles = ((data as Article[]) || []).map(hydrateArticle);
  const portalMetrics = articles.map((a) => {
    const clean = (a.content || '').replace(/<[^>]*>/g, ' ').trim();
    const wc = clean ? clean.split(/\s+/).length : 0;
    return {
      id: a.id,
      slug: a.slug,
      title: a.title,
      category_name: a.category_name,
      category_slug: a.category_slug,
      status: a.status,
      is_original: !a.source_url,
      word_count: wc,
      published_at: a.published_at,
      views_count: a.views_count || 0,
      has_instagram: Boolean(a.social_posts?.instagram),
      has_tiktok: Boolean(a.social_posts?.tiktok),
      has_youtube: Boolean(a.youtube_url || a.social_posts?.youtube),
    };
  });

  const published = portalMetrics.filter((a) => a.status === 'published');
  return {
    schema_version: '1.0',
    updated_at: new Date().toISOString(),
    DedicatedTablesReady: false,
    integration_health: {
      supabase: {
        status: 'connected',
        label: 'Supabase PostgreSQL',
        detail: `${articles.length} matérias carregadas em tempo real. Execute main_intelligence.py para popular concorrentes, áudio/vídeo e redes.`,
      },
    },
    own_metrics: {
      summary: {
        portal_total_articles: portalMetrics.length,
        portal_published_articles: published.length,
        portal_draft_articles: portalMetrics.length - published.length,
        portal_original_articles: portalMetrics.filter((a) => a.is_original).length,
        portal_adsense_ready_800w: portalMetrics.filter((a) => a.is_original && a.word_count >= 800).length,
        portal_avg_word_count: published.length
          ? Math.round(published.reduce((s, x) => s + x.word_count, 0) / published.length)
          : 0,
        portal_total_views: portalMetrics.reduce((s, x) => s + x.views_count, 0),
        social_crossposted_articles: portalMetrics.filter((a) => a.has_instagram || a.has_tiktok || a.has_youtube).length,
        social_unposted_published: published.filter((a) => !a.has_instagram && !a.has_tiktok).length,
      },
      portal_articles: portalMetrics,
      social_posts: [],
      search_console_queries: [],
      timing_heatmap: [],
      last_collected_at: null,
    },
    competitors: [],
    competitor_items: [],
    benchmark_summary: {},
    trends: [],
    quality_audits: [],
    recommendations: [],
    production_queue: [],
  };
}

async function getActiveState(): Promise<IntelligenceHubState> {
  const local = isLocalEnvironment() ? readLocalStateFile() : null;
  const cloud = await readCloudBridgeState();

  if (local && cloud.state) {
    const lTime = new Date(local.updated_at || 0).getTime();
    const cTime = new Date(cloud.state.updated_at || 0).getTime();
    return lTime >= cTime ? local : cloud.state;
  }
  if (local) return local;
  if (cloud.state) return cloud.state;
  return buildFallbackLiveState();
}

export async function GET(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  const { searchParams } = new URL(request.url);
  if (searchParams.get('sql') === '1') {
    let sql = '';
    try {
      if (fs.existsSync(SQL_SCHEMA_PATH)) {
        sql = fs.readFileSync(SQL_SCHEMA_PATH, 'utf8');
      }
    } catch {
      sql = '-- Arquivo supabase/schema_intelligence.sql';
    }
    return NextResponse.json({ sql });
  }

  const state = await getActiveState();
  return NextResponse.json({
    state,
    canRunLocalPython: isLocalEnvironment(),
  });
}

export async function POST(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  try {
    const body = await request.json();
    const action = body?.action as string;
    const state = await getActiveState();

    if (action === 'add_competitor') {
      const name = String(body?.name || '').trim();
      const url = String(body?.handle_or_url || '').trim();
      const platform = (body?.platform || 'portal') as IntelligenceCompetitor['platform'];
      const category_slug = String(body?.category_slug || 'inteligencia-artificial').trim();
      const feed_url = String(body?.feed_url || '').trim();

      if (!name || !url) {
        return NextResponse.json({ error: 'Informe nome e URL/canal do concorrente.' }, { status: 400 });
      }

      const id = 'comp-' + crypto.createHash('md5').update(url).digest('hex').slice(0, 10);
      const nextList = (state.competitors || []).filter((c) => c.handle_or_url !== url);
      nextList.unshift({
        id,
        name,
        platform,
        category_slug,
        handle_or_url: url,
        feed_url: feed_url || null,
        is_active: true,
        weight_editorial: 1.0,
      });
      state.competitors = nextList;
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'toggle_competitor') {
      const id = String(body?.id || '');
      state.competitors = (state.competitors || []).map((c) =>
        c.id === id ? { ...c, is_active: !c.is_active } : c
      );
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'delete_competitor') {
      const id = String(body?.id || '');
      state.competitors = (state.competitors || []).filter((c) => c.id !== id);
      state.competitor_items = (state.competitor_items || []).filter((it) => it.competitor_id !== id);
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'decide_audit') {
      const slug = String(body?.slug || '');
      const contentType = String(body?.content_type || 'article');
      const versionHash = String(body?.version_hash || '');
      const decision = body?.decision === 'approved' ? 'approved' : 'revision_requested';

      state.quality_audits = (state.quality_audits || []).map((a) => {
        if (a.slug === slug && a.content_type === contentType && a.version_hash === versionHash) {
          return {
            ...a,
            human_approval_status: decision,
            approved_by: session.email,
            approved_at: new Date().toISOString(),
          };
        }
        return a;
      });
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'toggle_queue_item') {
      const raw = body?.item || {};
      const id = String(raw.id || '').trim();
      if (!id) {
        return NextResponse.json({ error: 'ID da oportunidade ausente.' }, { status: 400 });
      }
      const currentQueue: ProductionQueueItem[] = Array.isArray(state.production_queue)
        ? [...state.production_queue]
        : [];
      const existingIdx = currentQueue.findIndex((q) => q.id === id);

      if (existingIdx >= 0 && currentQueue[existingIdx].status === 'queued') {
        currentQueue.splice(existingIdx, 1);
      } else {
        const nextItem: ProductionQueueItem = {
          id,
          source_kind:
            raw.source_kind === 'competitor_item' ||
            raw.source_kind === 'recommendation' ||
            raw.source_kind === 'quality_optimize'
              ? raw.source_kind
              : 'trend_gap',
          topic: String(raw.topic || 'Pauta sem título').trim().slice(0, 180),
          category_slug: String(raw.category_slug || 'inteligencia-artificial').trim(),
          suggested_angle: String(raw.suggested_angle || '').trim().slice(0, 600),
          evidence: Array.isArray(raw.evidence) ? raw.evidence.slice(0, 5) : [],
          findings: Array.isArray(raw.findings) ? raw.findings.slice(0, 6) : undefined,
          heat_score: typeof raw.heat_score === 'number' ? raw.heat_score : undefined,
          related_slug: raw.related_slug ? String(raw.related_slug).trim() : null,
          target_article: raw.target_article !== undefined ? Boolean(raw.target_article) : !raw.related_slug,
          target_social:
            raw.target_social !== undefined
              ? Boolean(raw.target_social)
              : raw.source_kind !== 'quality_optimize',
          publish_mode: raw.publish_mode === 'draft' ? 'draft' : 'published',
          status: 'queued',
          queued_at: new Date().toISOString(),
          queued_by: session.email,
          processed_at: null,
          result_slug: null,
          result_article_url: null,
          error_message: null,
        };
        if (existingIdx >= 0) {
          currentQueue[existingIdx] = nextItem;
        } else {
          currentQueue.unshift(nextItem);
        }
      }

      state.production_queue = currentQueue;
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'update_queue_item') {
      const id = String(body?.id || '').trim();
      const currentQueue: ProductionQueueItem[] = Array.isArray(state.production_queue)
        ? state.production_queue
        : [];
      state.production_queue = currentQueue.map((q) => {
        if (q.id !== id) return q;
        return {
          ...q,
          publish_mode:
            body?.publish_mode === 'draft' || body?.publish_mode === 'published'
              ? body.publish_mode
              : q.publish_mode,
          target_social:
            typeof body?.target_social === 'boolean' ? body.target_social : q.target_social,
          target_article:
            typeof body?.target_article === 'boolean' ? body.target_article : q.target_article,
          status: body?.reset_status ? 'queued' : q.status,
          error_message: body?.reset_status ? null : q.error_message,
        };
      });
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'remove_queue_item') {
      const id = String(body?.id || '').trim();
      state.production_queue = (state.production_queue || []).filter((q) => q.id !== id);
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'clear_done_queue') {
      state.production_queue = (state.production_queue || []).filter((q) => q.status !== 'done');
      await saveCloudBridgeState(state);
      return NextResponse.json({ ok: true, state });
    }

    if (action === 'run_local_scan') {
      if (!isLocalEnvironment()) {
        return NextResponse.json(
          {
            error:
              'Você está acessando pela Vercel (nuvem). Execute `run_intelligence.bat` ou `python main_intelligence.py run` na sua máquina local para atualizar sem consumir tokens.',
          },
          { status: 400 }
        );
      }

      const mode = String(body?.mode || 'run');
      const allowedModes = new Set(['run', 'metrics', 'competitors', 'audit', 'process-queue']);
      const safeMode = allowedModes.has(mode) ? mode : 'run';
      const scriptPath = path.join(process.cwd(), 'main_intelligence.py');
      const args =
        safeMode === 'run'
          ? [scriptPath, 'run', '--max-competitor-items', '4', '--audit-limit', '60']
          : safeMode === 'process-queue'
          ? [scriptPath, 'process-queue', '--max', '5']
          : [scriptPath, safeMode];

      const { stdout, stderr } = await execFileAsync('python', args, {
        cwd: process.cwd(),
        timeout: 600000,
        env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
      });

      const refreshed = await getActiveState();
      return NextResponse.json({
        ok: true,
        log: `${stdout || ''}\n${stderr || ''}`.trim(),
        state: refreshed,
      });
    }

    return NextResponse.json({ error: 'Ação desconhecida.' }, { status: 400 });
  } catch (err: any) {
    return NextResponse.json(
      { error: err?.message || 'Erro ao processar ação de inteligência.' },
      { status: 500 }
    );
  }
}
