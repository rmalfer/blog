import { NextResponse } from 'next/server';
import fs from 'fs';
import path from 'path';
import { execFile } from 'child_process';
import { promisify } from 'util';
import { getAdminSession } from '@/lib/admin-auth';
import { supabaseAdmin } from '@/lib/supabase';
import { hydrateArticle } from '@/lib/article-meta';
import { Article } from '@/lib/types';
import {
  SocialDecision,
  SocialPlatformStatus,
  SocialQueueItem,
  SocialQueueState,
  SocialQueueTargets,
  isPlatformDone,
} from '@/lib/social-queue-types';

const execFileAsync = promisify(execFile);
const SYNC_LOG_SOURCE = 'social_queue_state';
const LOCAL_STATE_PATH = path.join(process.cwd(), 'data', 'social', 'social_queue_state.json');
const PORTAL_BASE_URL = (process.env.NEXT_PUBLIC_SITE_URL || 'https://umfuturoproximo.com.br').replace(
  /\/+$/,
  ''
);

function isLocalEnvironment(): boolean {
  return process.env.VERCEL !== '1' && process.env.NODE_ENV !== 'production';
}

function emptyState(): SocialQueueState {
  return {
    version: 1,
    updated_at: new Date().toISOString(),
    last_sync_at: null,
    last_instagram_scan_at: null,
    last_instagram_scan_error: null,
    items: [],
  };
}

function readLocalStateFile(): SocialQueueState | null {
  try {
    if (fs.existsSync(LOCAL_STATE_PATH)) {
      const raw = fs.readFileSync(LOCAL_STATE_PATH, 'utf8');
      return JSON.parse(raw) as SocialQueueState;
    }
  } catch (err) {
    console.warn('social-queue readLocalStateFile warning:', err);
  }
  return null;
}

function writeLocalStateFileIfPossible(state: SocialQueueState) {
  if (!isLocalEnvironment()) return;
  try {
    const dir = path.dirname(LOCAL_STATE_PATH);
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(LOCAL_STATE_PATH, JSON.stringify(state, null, 2), 'utf8');
  } catch (err) {
    console.warn('social-queue writeLocalStateFileIfPossible warning:', err);
  }
}

async function readCloudState(): Promise<{ id?: string; state: SocialQueueState | null }> {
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
        state: data[0].details as SocialQueueState,
      };
    }
  } catch (err) {
    console.warn('social-queue readCloudState warning:', err);
  }
  return { state: null };
}

async function saveCloudState(state: SocialQueueState): Promise<SocialQueueState> {
  state.updated_at = new Date().toISOString();
  state.items = [...(state.items || [])].sort((a, b) => {
    const prioDiff = (b.priority || 0) - (a.priority || 0);
    if (prioDiff !== 0) return prioDiff;
    return String(b.published_at || '').localeCompare(String(a.published_at || ''));
  });

  writeLocalStateFileIfPossible(state);

  const existing = await readCloudState();
  const approvedCount = state.items.filter((i) => i.decision === 'approved').length;
  const now = state.updated_at;
  const payload = {
    source: SYNC_LOG_SOURCE,
    started_at: now,
    finished_at: now,
    status: 'completed',
    total_read: state.items.length,
    total_published: approvedCount,
    errors_count: 0,
    details: state,
  };

  if (existing.id) {
    await supabaseAdmin.from('sync_logs').update(payload).eq('id', existing.id);
  } else {
    await supabaseAdmin.from('sync_logs').insert([payload]);
  }
  return state;
}

function normStatus(val?: string | null): SocialPlatformStatus {
  const s = String(val || '').trim().toLowerCase();
  if (s === 'published' || s === 'sim') return 'published';
  if (s === 'scheduled' || s === 'agendado') return 'scheduled';
  if (s === 'inbox') return 'inbox';
  if (s === 'private' || s === 'privado') return 'private';
  if (s === 'error') return 'error';
  return 'pending';
}

async function loadMergedLiveState(): Promise<SocialQueueState> {
  const cloud = await readCloudState();
  const local = isLocalEnvironment() ? readLocalStateFile() : null;

  let base: SocialQueueState;
  if (cloud.state && local) {
    base =
      String(cloud.state.updated_at || '') >= String(local.updated_at || '')
        ? cloud.state
        : local;
  } else {
    base = cloud.state || local || emptyState();
  }

  const bySlug = new Map<string, SocialQueueItem>();
  for (const it of base.items || []) {
    if (it && it.slug) {
      bySlug.set(it.slug, { ...it });
    }
  }

  // Mescla artigos publicados recentes direto do Supabase para aparecerem em tempo real no painel
  try {
    const { data } = await supabaseAdmin
      .from('articles')
      .select('*')
      .eq('status', 'published')
      .order('published_at', { ascending: false })
      .range(0, 59);

    const articles = ((data as Article[]) || []).map(hydrateArticle);
    const now = new Date().toISOString();

    for (const art of articles) {
      if (!art.slug) continue;
      const sp = art.social_posts || {};
      const igSt = sp.instagram?.url || sp.instagram?.status === 'published' ? 'published' : 'pending';
      const ttSt = sp.tiktok?.url
        ? 'published'
        : sp.tiktok?.status === 'inbox'
          ? 'inbox'
          : 'pending';
      const ytSt = sp.youtube?.url || sp.youtube?.status === 'published' ? 'published' : 'pending';
      const xSt = sp.x?.url || sp.x?.status === 'published' ? 'published' : 'pending';

      const prev = bySlug.get(art.slug);
      if (prev) {
        prev.title = art.title || prev.title;
        prev.category_name = art.category_name || prev.category_name;
        prev.category_slug = art.category_slug || prev.category_slug;
        prev.image_url = art.image_url || prev.image_url;
        prev.published_at = art.published_at || prev.published_at;
        prev.excerpt = (art.excerpt || prev.excerpt || '').slice(0, 260);
        if (isPlatformDone(igSt)) prev.statuses.instagram = igSt;
        if (isPlatformDone(ttSt)) prev.statuses.tiktok = ttSt;
        if (isPlatformDone(ytSt)) prev.statuses.youtube = ytSt;
        if (isPlatformDone(xSt)) prev.statuses.x = xSt;
        if (sp.instagram?.url && !prev.urls.instagram) prev.urls.instagram = sp.instagram.url;
        if (sp.tiktok?.url && !prev.urls.tiktok) prev.urls.tiktok = sp.tiktok.url;
        if (sp.youtube?.url && !prev.urls.youtube) prev.urls.youtube = sp.youtube.url;
        if (sp.x?.url && !prev.urls.x) prev.urls.x = sp.x.url;
        bySlug.set(art.slug, prev);
      } else {
        bySlug.set(art.slug, {
          slug: art.slug,
          title: art.title,
          source_origin: 'portal',
          category_name: art.category_name || 'Inteligência Artificial',
          category_slug: art.category_slug || 'inteligencia-artificial',
          published_at: art.published_at || now,
          image_url: art.image_url || '',
          article_url: `${PORTAL_BASE_URL}/noticia/${art.slug}`,
          excerpt: (art.excerpt || '').slice(0, 260),
          has_video_asset: false,
          virality_score: null,
          quality_score: null,
          decision: 'pending',
          priority: 0,
          targets: {
            instagram: !isPlatformDone(igSt),
            tiktok: !isPlatformDone(ttSt),
            youtube: !isPlatformDone(ytSt),
            x: !isPlatformDone(xSt),
          },
          statuses: {
            instagram: normStatus(igSt),
            tiktok: normStatus(ttSt),
            youtube: normStatus(ytSt),
            x: normStatus(xSt),
          },
          urls: {
            instagram: sp.instagram?.url || '',
            tiktok: sp.tiktok?.url || '',
            youtube: sp.youtube?.url || '',
            x: sp.x?.url || '',
          },
          decided_at: null,
          decided_by: null,
          updated_at: now,
        });
      }
    }
  } catch (err) {
    console.warn('social-queue merge articles warning:', err);
  }

  const items = Array.from(bySlug.values()).sort((a, b) => {
    const prioDiff = (b.priority || 0) - (a.priority || 0);
    if (prioDiff !== 0) return prioDiff;
    return String(b.published_at || '').localeCompare(String(a.published_at || ''));
  });

  return {
    ...emptyState(),
    ...base,
    items,
  };
}

export async function GET() {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado.' }, { status: 401 });
  }

  try {
    const state = await loadMergedLiveState();
    return NextResponse.json({
      state,
      is_local: isLocalEnvironment(),
    });
  } catch (err) {
    console.error('GET /api/admin/social-queue error:', err);
    return NextResponse.json(
      { error: 'Erro ao carregar fila de publicação social.' },
      { status: 500 }
    );
  }
}

export async function POST(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado.' }, { status: 401 });
  }

  try {
    const body = await request.json();
    const action = String(body?.action || '');
    const now = new Date().toISOString();

    if (action === 'sync_now') {
      if (!isLocalEnvironment()) {
        const refreshed = await loadMergedLiveState();
        await saveCloudState(refreshed);
        return NextResponse.json({
          state: refreshed,
          message:
            'Artigos do portal atualizados. Para escanear novos Reels da Meta/Muse no Instagram, rode run_daily.bat ou `python main_social.py sync-queue` no PC local.',
        });
      }

      try {
        await execFileAsync('python', ['main_social.py', 'sync-queue'], {
          cwd: process.cwd(),
          timeout: 90_000,
        });
        const refreshed = await loadMergedLiveState();
        return NextResponse.json({
          state: refreshed,
          message: 'Sincronização concluída (Portal + Reels do Instagram/Muse)!',
        });
      } catch (err) {
        console.error('sync_now python error:', err);
        const refreshed = await loadMergedLiveState();
        return NextResponse.json({
          state: refreshed,
          message:
            'Falha ao executar `python main_social.py sync-queue` localmente. Verifique os logs do terminal.',
        });
      }
    }

    const state = await loadMergedLiveState();

    if (action === 'update_item') {
      const slug = String(body?.slug || '').trim();
      if (!slug) {
        return NextResponse.json({ error: 'Slug obrigatório.' }, { status: 400 });
      }
      const idx = state.items.findIndex((i) => i.slug === slug);
      if (idx === -1) {
        return NextResponse.json({ error: 'Item não encontrado na fila.' }, { status: 404 });
      }

      const item = { ...state.items[idx] };
      const decision = body?.decision as SocialDecision | undefined;
      const targets = body?.targets as Partial<SocialQueueTargets> | undefined;
      const priority = body?.priority as number | undefined;

      if (targets) {
        item.targets = {
          instagram:
            item.source_origin === 'muse'
              ? false
              : Boolean(targets.instagram ?? item.targets.instagram),
          tiktok: Boolean(targets.tiktok ?? item.targets.tiktok),
          youtube: Boolean(targets.youtube ?? item.targets.youtube),
          x: Boolean(targets.x ?? item.targets.x),
        };
      }
      if (decision && ['pending', 'approved', 'skipped'].includes(decision)) {
        item.decision = decision;
        item.decided_at = decision === 'pending' ? null : now;
        item.decided_by = decision === 'pending' ? null : session.email;
      } else {
        item.decided_at = now;
        item.decided_by = session.email;
      }
      if (typeof priority === 'number' && Number.isFinite(priority)) {
        item.priority = priority;
      }
      item.updated_at = now;
      state.items[idx] = item;

      const saved = await saveCloudState(state);
      return NextResponse.json({ state: saved, item });
    }

    if (action === 'bulk_action') {
      const slugs = Array.isArray(body?.slugs) ? (body.slugs as string[]) : [];
      const mode = String(body?.mode || '');
      const slugSet = new Set(slugs);
      let changed = 0;

      state.items = state.items.map((orig) => {
        if (!slugSet.has(orig.slug)) return orig;
        changed += 1;
        const next = { ...orig, targets: { ...orig.targets }, updated_at: now };

        if (mode === 'approve') {
          next.decision = 'approved';
          if (next.source_origin === 'muse') {
            next.targets.instagram = false;
            if (!next.targets.tiktok && !next.targets.youtube && !next.targets.x) {
              next.targets.tiktok = !isPlatformDone(next.statuses.tiktok);
              next.targets.youtube = !isPlatformDone(next.statuses.youtube);
            }
          }
          next.decided_at = now;
          next.decided_by = session.email;
        } else if (mode === 'approve_x_only') {
          next.decision = 'approved';
          next.targets = {
            instagram: false,
            tiktok: false,
            youtube: false,
            x: true,
          };
          next.decided_at = now;
          next.decided_by = session.email;
        } else if (mode === 'skip') {
          next.decision = 'skipped';
          next.decided_at = now;
          next.decided_by = session.email;
        } else if (mode === 'reset') {
          next.decision = 'pending';
          next.decided_at = null;
          next.decided_by = null;
        }
        return next;
      });

      const saved = await saveCloudState(state);
      return NextResponse.json({ state: saved, changed });
    }

    return NextResponse.json({ error: 'Ação inválida.' }, { status: 400 });
  } catch (err) {
    console.error('POST /api/admin/social-queue error:', err);
    return NextResponse.json(
      { error: 'Erro ao atualizar fila social.' },
      { status: 500 }
    );
  }
}
