import { NextResponse } from 'next/server';
import { revalidatePath } from 'next/cache';
import { getAdminSession } from '@/lib/admin-auth';
import { supabaseAdmin } from '@/lib/supabase';
import { embedArticleMeta, hydrateArticle, parseArticleMeta } from '@/lib/article-meta';
import { sanitizeArticleHtml } from '@/lib/html-guardrails';
import { Article } from '@/lib/types';

function revalidatePortalRoutes(slugs: string[] = [], categories: string[] = []) {
  try {
    revalidatePath('/', 'layout');
    revalidatePath('/');
    revalidatePath('/sitemap.xml');
    revalidatePath('/news-sitemap.xml');
    revalidatePath('/feed.xml');
    revalidatePath('/rss.xml');
    revalidatePath('/podcast');
    revalidatePath('/podcast/feed.xml');
    revalidatePath('/especial');
    revalidatePath('/links');
    for (const cat of new Set(categories.filter(Boolean))) {
      revalidatePath(`/categoria/${cat}`);
      revalidatePath(`/categoria/${cat}/feed.xml`);
    }
    for (const slug of new Set(slugs.filter(Boolean))) {
      revalidatePath(`/noticia/${slug}`);
    }
  } catch (err) {
    console.warn('revalidatePortalRoutes warning:', err);
  }
}

export async function GET(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  const { searchParams } = new URL(request.url);
  const id = searchParams.get('id');

  if (id) {
    const { data, error } = await supabaseAdmin
      .from('articles')
      .select('*')
      .eq('id', id)
      .single();

    if (error || !data) {
      return NextResponse.json({ error: 'Matéria não encontrada.' }, { status: 404 });
    }
    return NextResponse.json({ article: hydrateArticle(data as Article) });
  }

  // Carrega todos os artigos (ativos e inativos) sem perder registros
  const { data, error } = await supabaseAdmin
    .from('articles')
    .select('*')
    .order('published_at', { ascending: false })
    .range(0, 999);

  if (error) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }

  return NextResponse.json({
    articles: ((data as Article[]) || []).map(hydrateArticle),
  });
}

export async function POST(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  try {
    const payload = await request.json();
    const {
      additional_categories,
      categories: _ignoredCategories,
      youtube_url,
      social_posts,
      audio_meta,
      audio_url,
      ...dbPayload
    } = payload;

    if (typeof dbPayload.content === 'string') {
      dbPayload.content = embedArticleMeta(sanitizeArticleHtml(dbPayload.content), {
        primaryCategorySlug: dbPayload.category_slug || 'inteligencia-artificial',
        additionalCategories: Array.isArray(additional_categories) ? additional_categories : [],
        youtubeUrl: typeof youtube_url === 'string' ? youtube_url : null,
        socialPosts: social_posts && typeof social_posts === 'object' ? social_posts : null,
        audioMeta:
          audio_meta && typeof audio_meta === 'object'
            ? audio_meta
            : typeof audio_url === 'string' && audio_url.trim()
              ? { url: audio_url.trim() }
              : null,
      });
    }

    const { data, error } = await supabaseAdmin
      .from('articles')
      .insert([dbPayload])
      .select('*')
      .single();

    if (error) {
      return NextResponse.json({ error: error.message }, { status: 400 });
    }

    const hydrated = hydrateArticle(data as Article);
    revalidatePortalRoutes([hydrated.slug], hydrated.categories || [hydrated.category_slug]);
    return NextResponse.json({ article: hydrated }, { status: 201 });
  } catch (err: any) {
    return NextResponse.json({ error: err?.message || 'Erro ao criar artigo' }, { status: 400 });
  }
}

export async function PATCH(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  try {
    const body = await request.json();

    // 1. Atualização em massa por lista de IDs (preserva slug, published_at e created_at)
    if (Array.isArray(body?.ids) && body.ids.length > 0) {
      const updates: Record<string, any> = {
        updated_at: new Date().toISOString(),
      };
      if (body.status && ['published', 'draft', 'archived'].includes(body.status)) {
        updates.status = body.status;
      }
      if (typeof body.is_featured === 'boolean') {
        updates.is_featured = body.is_featured;
      }

      // Processa em lotes de 100 IDs para evitar URL muito longa no PostgREST
      const affectedSlugs: string[] = [];
      const affectedCats: string[] = [];
      const chunkSize = 100;

      for (let i = 0; i < body.ids.length; i += chunkSize) {
        const chunk = body.ids.slice(i, i + chunkSize);
        const { data, error } = await supabaseAdmin
          .from('articles')
          .update(updates)
          .in('id', chunk)
          .select('id, slug, category_slug, status, is_featured');

        if (error) {
          return NextResponse.json({ error: error.message }, { status: 400 });
        }
        for (const row of data || []) {
          affectedSlugs.push(row.slug);
          affectedCats.push(row.category_slug);
        }
      }

      revalidatePortalRoutes(affectedSlugs, affectedCats);
      return NextResponse.json({ updated: affectedSlugs.length });
    }

    // 2. Atualização individual por ID
    const id = body?.id as string | undefined;
    const updates = body?.updates as Record<string, any> | undefined;
    if (!id || !updates) {
      return NextResponse.json({ error: 'Informe id e updates ou ids.' }, { status: 400 });
    }

    const { data: existingRow } = await supabaseAdmin
      .from('articles')
      .select('*')
      .eq('id', id)
      .single();

    const oldMeta = existingRow
      ? parseArticleMeta(existingRow.content || '', existingRow.category_slug)
      : null;

    const {
      additional_categories,
      categories: _ignoredCategories,
      youtube_url,
      social_posts,
      audio_meta,
      audio_url,
      ...dbUpdates
    } = updates;

    const hasMetaChange =
      typeof dbUpdates.content === 'string' ||
      additional_categories !== undefined ||
      youtube_url !== undefined ||
      social_posts !== undefined ||
      audio_meta !== undefined ||
      audio_url !== undefined;

    if (hasMetaChange) {
      const baseContent = sanitizeArticleHtml(
        typeof dbUpdates.content === 'string'
          ? dbUpdates.content
          : oldMeta?.cleanContent || ''
      );
      const primaryCat =
        dbUpdates.category_slug || existingRow?.category_slug || 'inteligencia-artificial';
      const nextExtras =
        additional_categories !== undefined
          ? Array.isArray(additional_categories)
            ? additional_categories
            : []
          : oldMeta?.additionalCategories || [];
      const nextYoutube =
        youtube_url !== undefined
          ? typeof youtube_url === 'string'
            ? youtube_url
            : null
          : oldMeta?.youtubeUrl || null;
      const nextSocialPosts =
        social_posts !== undefined
          ? social_posts && typeof social_posts === 'object'
            ? social_posts
            : {}
          : oldMeta?.socialPosts || {};
      const nextAudioMeta =
        audio_meta !== undefined
          ? audio_meta && typeof audio_meta === 'object'
            ? audio_meta
            : null
          : audio_url !== undefined
            ? typeof audio_url === 'string' && audio_url.trim()
              ? { ...(oldMeta?.audioMeta || {}), url: audio_url.trim() }
              : null
            : oldMeta?.audioMeta || null;

      dbUpdates.content = embedArticleMeta(baseContent, {
        primaryCategorySlug: primaryCat,
        additionalCategories: nextExtras,
        youtubeUrl: nextYoutube,
        socialPosts: nextSocialPosts,
        audioMeta: nextAudioMeta,
      });
    }

    const safeUpdates = {
      ...dbUpdates,
      updated_at: new Date().toISOString(),
    };

    const { data, error } = await supabaseAdmin
      .from('articles')
      .update(safeUpdates)
      .eq('id', id)
      .select('*')
      .single();

    if (error) {
      return NextResponse.json({ error: error.message }, { status: 400 });
    }

    const hydrated = hydrateArticle(data as Article);
    const catsToRevalidate = [
      ...(oldMeta?.allCategories || []),
      ...(hydrated.categories || [hydrated.category_slug]),
    ];
    revalidatePortalRoutes([existingRow?.slug || '', hydrated.slug], catsToRevalidate);
    return NextResponse.json({ article: hydrated });
  } catch (err: any) {
    return NextResponse.json({ error: err?.message || 'Erro ao atualizar artigo' }, { status: 400 });
  }
}

export async function DELETE(request: Request) {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ error: 'Não autorizado' }, { status: 401 });
  }

  const { searchParams } = new URL(request.url);
  const id = searchParams.get('id');
  if (!id) {
    return NextResponse.json({ error: 'ID obrigatório' }, { status: 400 });
  }

  const { data: existing } = await supabaseAdmin
    .from('articles')
    .select('slug, category_slug, content')
    .eq('id', id)
    .single();

  const { error } = await supabaseAdmin.from('articles').delete().eq('id', id);
  if (error) {
    return NextResponse.json({ error: error.message }, { status: 400 });
  }

  if (existing) {
    const meta = parseArticleMeta(existing.content || '', existing.category_slug);
    revalidatePortalRoutes([existing.slug], meta.allCategories);
  } else {
    revalidatePortalRoutes();
  }

  return NextResponse.json({ deleted: true });
}
