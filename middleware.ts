import { NextRequest, NextResponse } from 'next/server';

const SUPABASE_URL =
  process.env.NEXT_PUBLIC_SUPABASE_URL || 'https://jupjgvmhjybsztjevsap.supabase.co';
const SUPABASE_KEY =
  process.env.SUPABASE_SERVICE_ROLE_KEY ||
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
  'sb_publishable_uDVjtCRetSOA0nBWlscWjA_uNfsiB-j';

const GONE_HTML = `<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Conteúdo Arquivado (410) | Um Futuro Próximo</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #fafafa;
      color: #171717;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }
    .card {
      max-width: 620px;
      width: 100%;
      background: #ffffff;
      border: 1px solid #e5e5e5;
      border-top: 4px solid #10b981;
      border-radius: 16px;
      padding: 36px 28px;
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.04);
    }
    .badge {
      display: inline-block;
      background: #0a0a0a;
      color: #34d399;
      font-size: 11px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      padding: 5px 10px;
      border-radius: 6px;
      margin-bottom: 14px;
    }
    h1 {
      margin: 0 0 12px;
      font-size: 26px;
      line-height: 1.2;
      font-weight: 900;
      color: #0a0a0a;
    }
    p {
      margin: 0 0 22px;
      font-size: 15px;
      line-height: 1.6;
      color: #525252;
    }
    .links {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    a {
      display: inline-block;
      text-decoration: none;
      font-size: 13px;
      font-weight: 700;
      padding: 10px 16px;
      border-radius: 8px;
      transition: background 0.15s ease;
    }
    a.primary {
      background: #0a0a0a;
      color: #ffffff;
    }
    a.primary:hover { background: #059669; }
    a.secondary {
      background: #f5f5f5;
      color: #171717;
      border: 1px solid #e5e5e5;
    }
    a.secondary:hover { background: #e5e5e5; }
  </style>
</head>
<body>
  <main class="card">
    <div class="badge">HTTP 410 • Conteúdo Removido</div>
    <h1>Este conteúdo foi permanentemente arquivado</h1>
    <p>
      Esta publicação não faz mais parte do acervo ativo do portal <strong>Um Futuro Próximo</strong>.
      Explore nossos guias técnicos aprofundados e análises atualizadas abaixo:
    </p>
    <div class="links">
      <a class="primary" href="/">Ir para a Página Inicial</a>
      <a class="secondary" href="/categoria/inteligencia-artificial">Inteligência Artificial</a>
      <a class="secondary" href="/categoria/robos-humanoides">Robôs Humanoides</a>
      <a class="secondary" href="/categoria/startups-futuro">Startups &amp; Futuro</a>
      <a class="secondary" href="/categoria/saude-biotec">Saúde &amp; Biotec</a>
      <a class="secondary" href="/categoria/especial">Área Especial</a>
    </div>
  </main>
</body>
</html>`;

export async function middleware(request: NextRequest) {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return NextResponse.next();
  }

  const pathname = request.nextUrl.pathname;
  const match = pathname.match(/^\/noticia\/([^/]+)\/?$/);
  if (!match) {
    return NextResponse.next();
  }

  const rawSlug = decodeURIComponent(match[1]).trim();
  if (!rawSlug || rawSlug.length > 260) {
    return NextResponse.next();
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 2000);

  try {
    const queryUrl = `${SUPABASE_URL}/rest/v1/articles?select=status&slug=eq.${encodeURIComponent(rawSlug)}&limit=1`;
    const res = await fetch(queryUrl, {
      headers: {
        apikey: SUPABASE_KEY,
        Authorization: `Bearer ${SUPABASE_KEY}`,
        Accept: 'application/json',
      },
      signal: controller.signal,
    });

    if (res.ok) {
      const rows = (await res.json()) as Array<{ status?: string }>;
      if (Array.isArray(rows) && rows.length > 0 && rows[0]?.status !== 'published') {
        return new NextResponse(request.method === 'HEAD' ? null : GONE_HTML, {
          status: 410,
          headers: {
            'Content-Type': 'text/html; charset=utf-8',
            'X-Robots-Tag': 'noindex, nofollow',
            'Cache-Control': 'public, s-maxage=3600, stale-while-revalidate=86400',
          },
        });
      }
    }
  } catch {
    // Em caso de timeout ou erro de rede, segue o fluxo padrão do Next.js
  } finally {
    clearTimeout(timeout);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ['/noticia/:slug*'],
};
