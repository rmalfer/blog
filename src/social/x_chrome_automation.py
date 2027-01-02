"""
Auditoria e Publicação Orgânica no X.com via Google Chrome Nativo (sem API/tokens).

Recursos principais:
1. Abre o Google Chrome real com perfil persistente (`data/social/chrome_x_profile`)
   para o usuário fazer login manualmente uma única vez (sem gerar/guardar tokens de API).
2. Avalia o perfil real no X.com (`@umfuturoproximo`) rolando a timeline e cruzando
   os tweets já publicados com todos os artigos do blog (Supabase) e a fila local
   (`x_manual_queue.json` + `social_history.json`).
3. Sincroniza automaticamente no histórico local o que já estava publicado no X.
4. Publica em lotes de 3 artigos (configurável) com aparência e cadência humanas:
   - Variação real de estilos editoriais (sem repetir "🚨 ... 👉 Leia completo:")
   - Opcionalmente reescreve cada post com Ollama local (Gemma) em tom jornalístico natural
   - Digitação variável, movimento suave de mouse, warm-up no feed e intervalos aleatórios
     entre posts (padrão 3 a 7 minutos)
   - Atualiza `social_history.json`, `POSTS_X_MANUAL.md`, Supabase e Google Sheets.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import logging
from pathlib import Path
import random
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import requests

from ..pipeline_supabase import load_settings
from .pipeline_social import (
    BASE_DIR,
    UFP_SOCIAL_COMMENT_RE,
    X_MANUAL_QUEUE_JSON,
    _rebuild_consolidated_x_manual_doc,
    fetch_supabase_articles,
    load_social_history,
    save_social_history,
    sync_article_social_posts_to_supabase,
)
from .script_generator import CATEGORY_HASHTAGS, _strip_html
from .x_chrome_cdp import DEFAULT_DEBUG_PORT, NativeChromeCDP

logger = logging.getLogger(__name__)

CHROME_PROFILE_DIR = BASE_DIR / 'data' / 'social' / 'chrome_x_profile'
X_AUDIT_REPORT_PATH = BASE_DIR / 'data' / 'social' / 'x_audit_report.json'
X_TCO_CACHE_PATH = BASE_DIR / 'data' / 'social' / 'x_tco_cache.json'
X_COVERS_CACHE_DIR = BASE_DIR / 'data' / 'social' / 'cache' / 'x_covers'

URL_RE = re.compile(r'https?://\S+', re.IGNORECASE)
NOTICIA_SLUG_RE = re.compile(r'umfuturoproximo\.com\.br/noticia/([a-z0-9\-]+)', re.IGNORECASE)
TCO_RE = re.compile(r'https?://t\.co/[A-Za-z0-9]+', re.IGNORECASE)

STOPWORDS_PT = {
    'para', 'como', 'mais', 'menos', 'sobre', 'entre', 'com', 'sem', 'uma', 'uns', 'umas',
    'pelo', 'pela', 'pelos', 'pelas', 'isso', 'essa', 'esse', 'este', 'esta', 'aqui',
    'onde', 'quando', 'porque', 'porquê', 'quais', 'qual', 'pode', 'podem', 'nova', 'novo',
    'novos', 'novas', 'seus', 'suas', 'tudo', 'cada', 'ainda', 'depois', 'antes', 'muito',
    'muitos', 'agora', 'hoje', 'brasil', 'mundo', 'leia', 'completo', 'completa', 'portal',
    'matéria', 'materia', 'reportagem', 'artigo', 'noticia', 'notícia', 'umfuturoproximo',
}


def _normalize_text(text: str) -> str:
    if not text:
        return ''
    nfkd = unicodedata.normalize('NFKD', text)
    ascii_txt = ''.join(ch for ch in nfkd if not unicodedata.combining(ch))
    ascii_txt = ascii_txt.lower()
    ascii_txt = re.sub(r'[^a-z0-9\s\-]', ' ', ascii_txt)
    return re.sub(r'\s+', ' ', ascii_txt).strip()


def _content_tokens(text: str) -> set:
    norm = _normalize_text(text)
    return {
        tok for tok in re.split(r'[\s\-]+', norm)
        if len(tok) >= 4 and tok not in STOPWORDS_PT and not tok.isdigit()
    }


def x_weighted_length(text: str) -> int:
    """Calcula o tamanho real no X.com (qualquer URL http/https conta como 23 chars)."""
    total = 0
    last = 0
    for m in URL_RE.finditer(text or ''):
        total += len(text[last:m.start()])
        total += 23
        last = m.end()
    total += len((text or '')[last:])
    return total


DANGLING_TAIL_WORDS = {
    'de', 'da', 'do', 'das', 'dos', 'em', 'no', 'na', 'nos', 'nas',
    'para', 'por', 'pelo', 'pela', 'com', 'sem', 'um', 'uma', 'uns', 'umas',
    'o', 'a', 'os', 'as', 'ao', 'aos', 'à', 'às', 'e', 'ou', 'que', 'se',
}


def _truncate_clean(text: str, max_chars: int) -> str:
    # Preserva quebras de parágrafo (\n\n) enquanto limpa espaços extras por linha
    lines = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in (text or '').strip().splitlines()]
    txt = '\n'.join(lines)
    txt = re.sub(r'\n{3,}', '\n\n', txt).strip()
    if len(txt) <= max_chars:
        return txt
    cut = txt[: max(1, max_chars - 1)].rsplit(' ', 1)[0].rstrip('.,;:-–—\n ')
    if not cut:
        cut = txt[: max(1, max_chars - 1)].rstrip('.,;:-–—\n ')
    # Evita cortar em preposição/artigo solto ("ao inaugurar um…")
    parts = cut.split(' ')
    while len(parts) > 3 and parts[-1].lower().strip('.,;:-()') in DANGLING_TAIL_WORDS:
        parts.pop()
    cut = ' '.join(parts).rstrip('.,;:-–—\n ')
    return cut + '…'


def _load_json_safe(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_json_safe(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def _resolve_tco_url(tco_url: str, cache: Dict[str, str]) -> str:
    key = tco_url.strip()
    if key in cache:
        return cache[key]
    try:
        r = requests.head(
            key,
            allow_redirects=False,
            timeout=6,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/134.0.0.0'},
        )
        loc = r.headers.get('Location') or r.headers.get('location') or ''
        if not loc and r.status_code in (405, 403):
            r2 = requests.get(
                key,
                allow_redirects=False,
                timeout=6,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/134.0.0.0'},
            )
            loc = r2.headers.get('Location') or r2.headers.get('location') or ''
        if loc:
            cache[key] = loc
            return loc
    except Exception:
        pass
    return ''


def load_x_manual_queue() -> Dict[str, Any]:
    return _load_json_safe(X_MANUAL_QUEUE_JSON)


# ---------------------------------------------------------------------------
# 1. Sessão & Login Manual no Chrome
# ---------------------------------------------------------------------------

def check_x_session_state(cdp: NativeChromeCDP) -> Dict[str, Any]:
    """Verifica na aba do Chrome se o usuário está logado no X.com ou se há tela de login/verificação."""
    return cdp.eval_js(
        """(() => {
            const href = window.location.href || '';
            const bodyText = (document.body && document.body.innerText ? document.body.innerText : '').slice(0, 1500);

            const hasAccountSwitcher = !!(
                document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]') ||
                document.querySelector('button[aria-label="Account menu"], button[aria-label="Menu da conta"]')
            );
            const hasComposeBtn = !!(
                document.querySelector('[data-testid="SideNav_NewTweet_Button"]') ||
                document.querySelector('a[href="/compose/post"]')
            );
            const profileLink = (
                document.querySelector('[data-testid="AppTabBar_Profile_Link"]') ||
                document.querySelector('a[aria-label="Profile"], a[aria-label="Perfil"]')
            );
            const hasTweetBox = !!(
                document.querySelector('[data-testid="tweetTextarea_0"]') ||
                document.querySelector('textarea[aria-label="What\\'s happening?"], textarea[aria-label*="acontecendo"], textarea[aria-label*="Post text"]')
            );

            const isLoginUrl = /\\/(i\\/flow\\/login|login|i\\/flow\\/signup)/i.test(href);
            const isChallengeUrl = /\\/(account\\/access|i\\/flow\\/consent|authenticate)/i.test(href);
            const hasChallengeText = /verify your identity|confirme sua identidade|are you a robot|você é um robô|arkose|captcha|unusual login/i.test(bodyText);

            let loggedHandle = '';
            if (profileLink && profileLink.getAttribute('href')) {
                loggedHandle = profileLink.getAttribute('href').replace(/^\\/+/, '').split('/')[0];
            }
            if (!loggedHandle) {
                const accBtn = document.querySelector('button[aria-label="Account menu"], button[aria-label="Menu da conta"]');
                if (accBtn) {
                    const m = (accBtn.innerText || '').match(/@([A-Za-z0-9_]+)/);
                    if (m) loggedHandle = m[1];
                }
            }

            return {
                href,
                logged_in: !isLoginUrl && !isChallengeUrl && (hasAccountSwitcher || hasComposeBtn || !!profileLink || hasTweetBox),
                is_login_page: isLoginUrl,
                needs_human_check: isChallengeUrl || hasChallengeText,
                logged_handle: loggedHandle,
            };
        })()""",
        await_promise=False,
    ) or {'href': '', 'logged_in': False, 'is_login_page': False, 'needs_human_check': False, 'logged_handle': ''}


def ensure_logged_in(
    cdp: NativeChromeCDP,
    expected_handle: str = 'umfuturoproximo',
    max_wait_seconds: int = 360,
) -> Dict[str, Any]:
    """
    Garante que o usuário esteja logado no X.com dentro do Chrome nativo.
    Se não estiver logado (ou se o X pedir verificação), pausa e aguarda o usuário
    concluir manualmente na janela do Chrome — sem tocar em senhas ou tokens.
    """
    cur = cdp.current_url()
    if 'x.com' not in cur.lower() and 'twitter.com' not in cur.lower():
        cdp.navigate('https://x.com/home')

    time.sleep(1.5)
    state = check_x_session_state(cdp)

    if state.get('logged_in') and not state.get('needs_human_check'):
        logged = state.get('logged_handle') or expected_handle
        print(f"✅ Sessão ativa no X.com detectada (@{logged})!")
        return state

    if not state.get('is_login_page') and not state.get('needs_human_check'):
        cdp.navigate('https://x.com/i/flow/login')
        time.sleep(2.0)
        state = check_x_session_state(cdp)
        if state.get('logged_in'):
            return state

    print("\n" + "=" * 68)
    print("🔐 LOGIN MANUAL NECESSÁRIO NO GOOGLE CHROME")
    print("=" * 68)
    print(f"1. Olhe a janela do Google Chrome que foi aberta (conta esperada: @{expected_handle}).")
    print("2. Faça login normalmente (incluindo 2FA ou qualquer verificação do X, se aparecer).")
    print("3. O script detectará automaticamente assim que o feed do X carregar.")
    print(f"   (Perfil salvo localmente em: {CHROME_PROFILE_DIR})")
    print("   Pressione Ctrl+C aqui no terminal se quiser cancelar.")
    print("=" * 68 + "\n")

    deadline = time.time() + max_wait_seconds
    while time.time() < deadline:
        time.sleep(2.0)
        try:
            state = check_x_session_state(cdp)
            if state.get('logged_in') and not state.get('needs_human_check'):
                logged = state.get('logged_handle') or expected_handle
                print(f"✅ Login confirmado no Chrome (@{logged})! Continuando...\n")
                time.sleep(random.uniform(1.5, 2.8))
                return state
        except Exception:
            pass

    raise TimeoutError("Tempo esgotado aguardando o login manual no X.com.")


def pause_if_human_verification_needed(cdp: NativeChromeCDP, context: str = '') -> None:
    """Se o X exibir qualquer desafio/verificação humana, pausa e deixa o usuário resolver no Chrome."""
    state = check_x_session_state(cdp)
    if not state.get('needs_human_check'):
        return
    print("\n⚠️  O X.com exibiu uma tela de verificação/segurança" + (f" ({context})" if context else "") + ".")
    print("👉 Resolva diretamente na janela do Chrome. Assim que terminar, pressione ENTER aqui...")
    input()
    time.sleep(random.uniform(1.5, 2.5))


# ---------------------------------------------------------------------------
# 2. Auditoria do Perfil Real no X.com vs Blog (Supabase) + Fila Local
# ---------------------------------------------------------------------------

def _extract_x_meta_from_supabase_content(raw_content: str) -> Dict[str, Any]:
    """Lê os metadados <!-- ufp-social:{...} --> gravados no artigo do Supabase."""
    if not raw_content:
        return {}
    for m in UFP_SOCIAL_COMMENT_RE.finditer(raw_content):
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, dict) and isinstance(parsed.get('x'), dict):
                return parsed['x']
        except Exception:
            pass
    return {}


def _extract_tweet_id_from_url(url: str) -> str:
    if not url:
        return ''
    m = re.search(r'/status/(\d+)', url)
    return m.group(1) if m else ''


def _collect_known_tweet_ids(history: Dict[str, Any], articles: List[Dict[str, Any]]) -> set:
    """Coleta todos os tweet_ids já conhecidos no histórico local e no Supabase."""
    known = set()
    for entry in (history or {}).values():
        if not isinstance(entry, dict):
            continue
        tid = str(entry.get('x_tweet_id') or '').strip() or _extract_tweet_id_from_url(entry.get('x_url') or '')
        if tid:
            known.add(tid)
    for art in (articles or []):
        x_meta = _extract_x_meta_from_supabase_content(art.get('content') or '')
        tid = _extract_tweet_id_from_url(x_meta.get('url') or '')
        if tid:
            known.add(tid)
    return known


def scrape_profile_posts(
    cdp: NativeChromeCDP,
    handle: str = 'umfuturoproximo',
    max_scrolls: int = 28,
    resolve_tco: bool = True,
    known_tweet_ids: Optional[set] = None,
    full_scan: bool = False,
) -> List[Dict[str, Any]]:
    """
    Navega até https://x.com/<handle>, rola a timeline suavemente e coleta
    os posts publicados pela conta.
    Em modo incremental (padrão quando `full_scan=False`), para automaticamente
    assim que encontra 3 posts seguidos já registrados no banco/histórico —
    evitando rolar centenas de posts antigos.
    """
    clean_handle = handle.strip().lstrip('@')
    profile_url = f"https://x.com/{clean_handle}"
    mode_lbl = "varredura completa" if full_scan else "varredura incremental (só novos no topo)"
    print(f"🔎 Analisando {profile_url} ({mode_lbl})...")
    cdp.navigate(profile_url)
    pause_if_human_verification_needed(cdp, context='perfil X.com')

    # Espera os primeiros tweets aparecerem (X 2026 usa <article> sem data-testid)
    cdp.wait_for_selector('article', timeout=18.0)
    try:
        cdp.eval_js('window.scrollTo(0, 0)', await_promise=False)
    except Exception:
        pass
    time.sleep(random.uniform(1.2, 2.2))

    collected: Dict[str, Dict[str, Any]] = {}
    ordered_ids: List[str] = []
    stagnant_rounds = 0
    last_count = 0
    known_set = known_tweet_ids or set()
    stopped_early = False

    extract_js = f"""(() => {{
        const targetHandle = {json.dumps(clean_handle.lower())};
        const articles = Array.from(document.querySelectorAll('article'));
        const out = [];
        for (const art of articles) {{
            const timeEl = art.querySelector('time');
            const statusLinks = Array.from(art.querySelectorAll('a[href*="/status/"]'));
            let matched = null;
            for (const sl of statusLinks) {{
                const href = sl.getAttribute('href') || '';
                const m = href.match(/^\\/([^\\/]+)\\/status\\/(\\d+)/);
                if (m) {{
                    matched = m;
                    break;
                }}
            }}
            if (!matched) continue;
            const author = (matched[1] || '').toLowerCase();
            const tweetId = matched[2];
            // Ignora retweets puros de outras contas
            if (author !== targetHandle) continue;

            const textEl = art.querySelector('[data-testid="tweetText"]');
            const text = textEl ? (textEl.innerText || '').trim() : (art.innerText || '').trim();

            const links = [];
            for (const a of art.querySelectorAll('a[href]')) {{
                const h = a.getAttribute('href') || '';
                const t = (a.innerText || '').trim();
                const aria = (a.getAttribute('aria-label') || '').trim();
                if (h.startsWith('http') || t.includes('umfuturoproximo') || aria.includes('umfuturoproximo')) {{
                    links.push({{ href: h, text: t, aria }});
                }}
            }}

            const cardEl = art.querySelector('[data-testid="card.wrapper"]');
            const cardText = cardEl ? (cardEl.innerText || '').trim() : '';

            out.push({{
                tweet_id: tweetId,
                tweet_url: 'https://x.com/' + matched[1] + '/status/' + tweetId,
                author: matched[1],
                datetime: timeEl ? (timeEl.getAttribute('datetime') || '') : '',
                text,
                card_text: cardText,
                links,
            }});
        }}
        return {{
            items: out,
            scrollY: window.scrollY,
            scrollHeight: document.body ? document.body.scrollHeight : 0,
        }};
    }})()"""

    for step in range(max_scrolls):
        snapshot = cdp.eval_js(extract_js, await_promise=False) or {}
        for item in snapshot.get('items') or []:
            tid = item.get('tweet_id')
            if tid and tid not in collected:
                collected[tid] = item
                ordered_ids.append(tid)

        # Parada inteligente incremental: se os últimos 3 tweets vistos (ignorando 1º fixado) já estão no banco, para!
        if not full_scan and known_set and len(ordered_ids) >= 3:
            tail = ordered_ids[1:] if len(ordered_ids) >= 4 else ordered_ids
            if len(tail) >= 3 and all(tid in known_set for tid in tail[-3:]):
                stopped_early = True
                break

        cur_count = len(collected)
        if cur_count == last_count:
            stagnant_rounds += 1
        else:
            stagnant_rounds = 0
            last_count = cur_count

        if stagnant_rounds >= 6:
            break

        # Rolagem natural com pausa variável
        cdp.human_scroll(delta_y=random.randint(780, 1150))
        time.sleep(random.uniform(1.3, 2.2))

    posts = list(collected.values())
    posts.sort(key=lambda p: p.get('datetime') or '', reverse=True)

    # Resolve t.co (com cache local) para identificar slugs exatos do portal
    if resolve_tco and posts:
        tco_cache = _load_json_safe(X_TCO_CACHE_PATH)
        cache_dirty = False
        for post in posts:
            resolved_urls: List[str] = []
            candidates = set()
            for lnk in post.get('links') or []:
                href = lnk.get('href') or ''
                if TCO_RE.match(href):
                    candidates.add(href)
            for m in TCO_RE.finditer(post.get('text') or ''):
                candidates.add(m.group(0))

            for tco in candidates:
                existed = tco in tco_cache
                dest = _resolve_tco_url(tco, tco_cache)
                if dest:
                    resolved_urls.append(dest)
                    if not existed:
                        cache_dirty = True
            post['resolved_urls'] = resolved_urls

        if cache_dirty:
            _save_json_safe(X_TCO_CACHE_PATH, tco_cache)

    early_note = " (parada incremental inteligente ao alcançar posts já no banco)" if stopped_early else ""
    print(f"📊 Lidos {len(posts)} post(s) no topo de @{clean_handle}{early_note}.")
    return posts


def _match_item_to_scraped_posts(
    slug: str,
    title: str,
    prepared_text: str,
    scraped_posts: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Cruza um artigo (ou vídeo Muse) com os tweets coletados ao vivo no perfil do X.
    Retorna o tweet correspondente se houver match confiável (URL/slug exato, slug truncado ou texto).
    """
    slug_low = (slug or '').strip().lower()
    title_tokens = _content_tokens(title)
    prep_first_line = ''
    if prepared_text:
        first = prepared_text.strip().splitlines()[0]
        prep_first_line = _normalize_text(re.sub(r'^[^\w]+', '', first))

    best_match: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for post in scraped_posts:
        # Extrai eventual slug explícito de /noticia/<slug> presente no tweet (para evitar falso positivo cruzado)
        post_noticia_slugs = set()
        for rurl in post.get('resolved_urls') or []:
            m_slug = NOTICIA_SLUG_RE.search(rurl.lower())
            if m_slug:
                post_noticia_slugs.add(m_slug.group(1).rstrip('-'))

        # 1. Match exato por URL resolvida (t.co -> umfuturoproximo.com.br/noticia/<slug>)
        for rurl in post.get('resolved_urls') or []:
            rlow = rurl.lower()
            if f"/noticia/{slug_low}" in rlow:
                return {**post, '_match_reason': 'exact_resolved_url'}

        # Se o tweet aponta explicitamente para OUTRA matéria /noticia/<outro-slug>, nunca dá match neste slug
        if post_noticia_slugs and slug_low and not any(
            slug_low == s or slug_low.startswith(s) for s in post_noticia_slugs
        ):
            continue

        # 2. Match por texto/link visível (incluindo slug truncado pelo X com "…")
        blob_parts = [post.get('text') or '', post.get('card_text') or '']
        for lnk in post.get('links') or []:
            blob_parts.append(lnk.get('text') or '')
            blob_parts.append(lnk.get('href') or '')
            blob_parts.append(lnk.get('aria') or '')
        raw_blob = ' '.join(blob_parts)
        low_blob = raw_blob.lower()

        if slug_low and not slug_low.startswith('muse-'):
            if f"/noticia/{slug_low}" in low_blob:
                return {**post, '_match_reason': 'exact_slug_in_text'}
            # Slug truncado no card/link (ex.: umfuturoproximo.com.br/noticia/como-rodar-llms-loca...)
            found_prefixes = [m.group(1).rstrip('-') for m in NOTICIA_SLUG_RE.finditer(low_blob)]
            for found_prefix in found_prefixes:
                if len(found_prefix) >= 14 and slug_low.startswith(found_prefix):
                    return {**post, '_match_reason': f'prefix_slug:{found_prefix}'}
            # Se o texto já menciona um /noticia/<outro-prefixo> incompatível, descarta
            if any(len(p) >= 10 and not slug_low.startswith(p) for p in found_prefixes):
                continue

        # 3. Match por primeira linha do texto preparado (com verificação de 2ª linha / tokens para evitar ganchos duplicados)
        post_norm = _normalize_text(post.get('text') or '')
        card_norm = _normalize_text(post.get('card_text') or '')
        combined_norm = f"{post_norm} {card_norm}".strip()
        post_tokens = _content_tokens(raw_blob)

        if prep_first_line and len(prep_first_line) >= 24 and prep_first_line in combined_norm:
            if slug_low.startswith('muse-'):
                return {**post, '_match_reason': 'prepared_hook_match'}
            # Para artigos do blog, confirma com pelo menos 2 palavras-chave do título ou 2ª linha do texto preparado
            prep_lines = [ln.strip() for ln in (prepared_text or '').splitlines() if ln.strip() and not ln.strip().startswith('#') and 'http' not in ln.lower()]
            second_norm = _normalize_text(prep_lines[1])[:36] if len(prep_lines) >= 2 else ''
            overlap_cnt = len(title_tokens & post_tokens) if (title_tokens and post_tokens) else 0
            if (second_norm and len(second_norm) >= 18 and second_norm in combined_norm) or overlap_cnt >= 3:
                return {**post, '_match_reason': 'prepared_hook_verified'}

        # 4. Match por sobreposição forte de palavras-chave do título
        if title_tokens and len(title_tokens) >= 4 and post_tokens:
            overlap = len(title_tokens & post_tokens)
            ratio = overlap / len(title_tokens)
            if overlap >= 5 and ratio >= 0.65 and ratio > best_score:
                best_score = ratio
                best_match = {**post, '_match_reason': f'title_overlap:{overlap}/{len(title_tokens)}'}

    return best_match


def evaluate_x_status(
    settings_path: Optional[str] = None,
    cdp: Optional[NativeChromeCDP] = None,
    max_scrolls: int = 28,
    include_muse: bool = True,
    sync_found_to_history: bool = True,
    sync_to_supabase: bool = False,
    order: str = 'newest',
    full_scan: bool = False,
) -> Dict[str, Any]:
    """
    Avalia o estado completo usando o banco (Supabase `ufp-social`) + histórico local
    como fonte primária (instantâneo mesmo com centenas de artigos).
    Se `cdp` for fornecido, faz varredura incremental rápida no topo do perfil do X
    (ou completa com `full_scan=True`) apenas para capturar posts feitos fora do script.
    """
    settings = load_settings(settings_path)
    social_cfg = settings.get('social', {})
    portal_base = settings.get('portal', {}).get('base_url', 'https://umfuturoproximo.com.br').rstrip('/')
    x_handle = (social_cfg.get('x_handle') or '@umfuturoproximo').strip()

    articles = fetch_supabase_articles(settings, limit=1000)
    history = load_social_history()
    queue = load_x_manual_queue()
    known_tweet_ids = _collect_known_tweet_ids(history, articles)

    scraped_posts: List[Dict[str, Any]] = []
    if cdp is not None:
        scraped_posts = scrape_profile_posts(
            cdp,
            handle=x_handle,
            max_scrolls=max_scrolls,
            known_tweet_ids=known_tweet_ids,
            full_scan=full_scan,
        )

    published_items: List[Dict[str, Any]] = []
    pending_articles: List[Dict[str, Any]] = []
    pending_muse: List[Dict[str, Any]] = []
    newly_synced: List[Dict[str, Any]] = []

    history_changed = False

    # 1. Avalia todos os artigos publicados no Supabase
    for art in articles:
        slug = (art.get('slug') or '').strip()
        if not slug:
            continue
        title = (art.get('title') or '').strip()
        article_url = f"{portal_base}/noticia/{slug}"
        q_entry = queue.get(slug) or {}
        h_entry = history.get(slug) or {}
        db_x_meta = _extract_x_meta_from_supabase_content(art.get('content') or '')
        in_supabase_db = bool(
            db_x_meta.get('status') == 'published' or _extract_tweet_id_from_url(db_x_meta.get('url') or '')
        )
        in_history = (h_entry.get('x_status') == 'published')

        live_match = None
        if scraped_posts and not (in_supabase_db and in_history):
            live_match = _match_item_to_scraped_posts(
                slug=slug,
                title=title,
                prepared_text=q_entry.get('x_post_text') or '',
                scraped_posts=scraped_posts,
            )

        x_url = (
            (live_match.get('tweet_url') if live_match else '')
            or (db_x_meta.get('url') or '')
            or (h_entry.get('x_url') or '')
        )

        if live_match or in_supabase_db or in_history:
            if in_supabase_db and in_history:
                source = 'supabase_db'
            elif in_supabase_db:
                source = 'supabase_db'
            elif live_match and in_history:
                source = 'live_and_history'
            elif live_match:
                source = 'profile_live'
            else:
                source = 'history'

            published_items.append({
                'kind': 'article',
                'slug': slug,
                'title': title,
                'published_at': art.get('published_at') or '',
                'article_url': article_url,
                'x_url': x_url,
                'source': source,
                'match_reason': live_match.get('_match_reason', '') if live_match else source,
            })

            # Sincroniza Supabase -> histórico local se o banco já tinha o post
            if sync_found_to_history and in_supabase_db and not in_history:
                h_entry.setdefault('title', title)
                h_entry.setdefault('article_url', article_url)
                h_entry['x_status'] = 'published'
                h_entry['x_url'] = db_x_meta.get('url') or ''
                h_entry['x_tweet_id'] = _extract_tweet_id_from_url(db_x_meta.get('url') or '')
                h_entry['x_published_at'] = db_x_meta.get('published_at') or datetime.now().isoformat()
                h_entry['x_detected_via'] = 'supabase_db'
                history[slug] = h_entry
                history_changed = True

            # Se encontrou no perfil ao vivo e ainda não estava salvo (ou sem URL) no histórico, sincroniza!
            if sync_found_to_history and live_match and (not in_history or not h_entry.get('x_url')):
                h_entry.setdefault('title', title)
                h_entry.setdefault('article_url', article_url)
                h_entry['x_status'] = 'published'
                h_entry['x_url'] = live_match['tweet_url']
                h_entry['x_tweet_id'] = live_match.get('tweet_id', '')
                h_entry['x_published_at'] = live_match.get('datetime') or h_entry.get('x_published_at') or datetime.now().isoformat()
                h_entry['x_detected_via'] = 'chrome_profile_audit'
                history[slug] = h_entry
                history_changed = True
                newly_synced.append({
                    'slug': slug,
                    'title': title,
                    'x_url': live_match['tweet_url'],
                    'match_reason': live_match.get('_match_reason', ''),
                })
                if sync_to_supabase:
                    sync_article_social_posts_to_supabase(
                        settings,
                        slug,
                        {'x': {'url': live_match['tweet_url'], 'status': 'published', 'published_at': h_entry['x_published_at']}},
                    )
        else:
            video_path = q_entry.get('video_path') or h_entry.get('reel_mp4') or ''
            cover_path = q_entry.get('cover_path') or h_entry.get('cover_jpg') or ''
            has_video = bool(video_path and Path(video_path).exists())
            has_cover = bool(cover_path and Path(cover_path).exists())

            pending_articles.append({
                'kind': 'article',
                'slug': slug,
                'title': title,
                'excerpt': art.get('excerpt') or '',
                'content': art.get('content') or '',
                'category_name': art.get('category_name') or 'Inteligência Artificial',
                'category_slug': art.get('category_slug') or 'inteligencia-artificial',
                'image_url': art.get('image_url') or '',
                'published_at': art.get('published_at') or '',
                'article_url': article_url,
                'in_manual_queue': slug in queue,
                'has_video': has_video,
                'video_path': video_path if has_video else '',
                'has_cover': has_cover,
                'cover_path': cover_path if has_cover else '',
                'prepared_x_text': q_entry.get('x_post_text') or '',
                'prepared_x_no_link': q_entry.get('x_post_no_link') or '',
                'prepared_x_reply': q_entry.get('x_reply_text') or '',
            })

    # 2. Avalia vídeos Muse (externos) presentes na fila manual
    for slug, q_entry in queue.items():
        if not slug.startswith('muse-'):
            continue
        h_entry = history.get(slug) or {}
        title = q_entry.get('title') or slug
        live_match = _match_item_to_scraped_posts(
            slug=slug,
            title=title.replace('(Muse)', '').strip(),
            prepared_text=q_entry.get('x_post_text') or '',
            scraped_posts=scraped_posts,
        ) if scraped_posts else None
        in_history = (h_entry.get('x_status') == 'published')

        if live_match or in_history:
            if sync_found_to_history and live_match and (not in_history or not h_entry.get('x_url')):
                h_entry.setdefault('title', title)
                h_entry['x_status'] = 'published'
                h_entry['x_url'] = live_match['tweet_url']
                h_entry['x_tweet_id'] = live_match.get('tweet_id', '')
                h_entry['x_published_at'] = live_match.get('datetime') or datetime.now().isoformat()
                h_entry['x_detected_via'] = 'chrome_profile_audit'
                history[slug] = h_entry
                history_changed = True
                newly_synced.append({'slug': slug, 'title': title, 'x_url': live_match['tweet_url']})
            published_items.append({
                'kind': 'muse',
                'slug': slug,
                'title': title,
                'published_at': q_entry.get('updated_at') or '',
                'article_url': q_entry.get('article_url') or portal_base,
                'x_url': (live_match.get('tweet_url') if live_match else '') or (h_entry.get('x_url') or ''),
                'source': 'live_and_history' if (live_match and in_history) else ('profile_live' if live_match else 'history'),
            })
        else:
            video_path = q_entry.get('video_path') or ''
            pending_muse.append({
                'kind': 'muse',
                'slug': slug,
                'title': title,
                'excerpt': '',
                'content': '',
                'category_name': 'Robôs Humanoides',
                'category_slug': 'robos-humanoides',
                'image_url': '',
                'published_at': q_entry.get('updated_at') or '',
                'article_url': q_entry.get('article_url') or portal_base,
                'in_manual_queue': True,
                'has_video': bool(video_path and Path(video_path).exists()),
                'video_path': video_path if (video_path and Path(video_path).exists()) else '',
                'has_cover': False,
                'cover_path': '',
                'prepared_x_text': q_entry.get('x_post_text') or '',
                'prepared_x_no_link': q_entry.get('x_post_no_link') or '',
                'prepared_x_reply': q_entry.get('x_reply_text') or '',
            })

    if history_changed:
        save_social_history(history)
        try:
            _rebuild_consolidated_x_manual_doc(queue, x_handle=x_handle)
        except Exception as e:
            logger.debug("Aviso ao reconstruir POSTS_X_MANUAL.md: %s", e)

    # Carrega fila de curadoria social (opt-out para X.com: respeita itens ignorados ou com X desmarcado)
    social_queue_map: Dict[str, Dict[str, Any]] = {}
    try:
        from .queue_store import SocialQueueStore
        social_queue_map = SocialQueueStore(settings=settings).get_item_map()
    except Exception:
        social_queue_map = {}

    def _is_excluded_for_x(item_slug: str) -> bool:
        qi = social_queue_map.get(item_slug)
        if not qi:
            return False
        if qi.get('decision') == 'skipped':
            return True
        targets = qi.get('targets') or {}
        if targets.get('x') is False:
            return True
        return False

    def _queue_priority_for(item_slug: str) -> int:
        qi = social_queue_map.get(item_slug)
        return int(qi.get('priority') or 0) if qi else 0

    pending_articles = [it for it in pending_articles if not _is_excluded_for_x(it['slug'])]
    pending_muse = [it for it in pending_muse if not _is_excluded_for_x(it['slug'])]

    # Ordenação dos pendentes (prioridade da fila primeiro, depois data)
    reverse_sort = (order != 'oldest')
    pending_articles.sort(key=lambda x: (_queue_priority_for(x['slug']), x.get('published_at') or ''), reverse=reverse_sort)
    pending_muse.sort(key=lambda x: (_queue_priority_for(x['slug']), x.get('published_at') or ''), reverse=reverse_sort)

    pending_queue = list(pending_articles)
    if include_muse:
        pending_queue.extend(pending_muse)
        pending_queue.sort(key=lambda x: (_queue_priority_for(x['slug']), x.get('published_at') or ''), reverse=reverse_sort)

    report = {
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'x_handle': x_handle,
        'scraped_profile_posts': len(scraped_posts),
        'total_blog_articles': len(articles),
        'published_on_x_count': len([p for p in published_items if p['kind'] == 'article']),
        'published_muse_on_x_count': len([p for p in published_items if p['kind'] == 'muse']),
        'pending_articles_count': len(pending_articles),
        'pending_muse_count': len(pending_muse),
        'newly_synced_from_profile': newly_synced,
        'published_items': published_items,
        'pending_articles': [
            {k: v for k, v in item.items() if k != 'content'}
            for item in pending_articles
        ],
        'pending_muse': [
            {k: v for k, v in item.items() if k != 'content'}
            for item in pending_muse
        ],
        '_pending_full': pending_queue,  # Mantido em memória para geração de copy
    }

    # Salva snapshot limpo em disco (sem o HTML completo em _pending_full)
    disk_report = {k: v for k, v in report.items() if k != '_pending_full'}
    _save_json_safe(X_AUDIT_REPORT_PATH, disk_report)

    return report


# ---------------------------------------------------------------------------
# 3. Redação Orgânica Anti-Robô (variando tom, estrutura e ritmo)
# ---------------------------------------------------------------------------

EDITORIAL_STYLES = [
    'editorial_direto',      # Tese limpa e direta, tom de jornalista/editor, sem emoji exagerado
    'pergunta_reflexiva',    # Abre com pergunta genuína que desperta curiosidade + breve contexto
    'fato_concreto',         # Destaca um dado/fato prático do texto + comentário curto
    'comentario_enxuto',     # Bem curto (1-2 frases), natural, cara de post escrito na hora
]


def _extract_clean_sentences(item: Dict[str, Any]) -> List[str]:
    excerpt = _strip_html(item.get('excerpt') or '')
    body = _strip_html(item.get('content') or '')
    combined = f"{excerpt} {body[:1200]}".strip()
    if not combined:
        return []
    raw_sents = re.split(r'(?<=[.!?])\s+', combined)
    out = []
    for s in raw_sents:
        s = re.sub(r'\s+', ' ', s).strip()
        if 35 <= len(s) <= 210:
            out.append(s)
        if len(out) >= 4:
            break
    return out


def _compose_with_ollama(
    item: Dict[str, Any],
    style: str,
    settings: Dict[str, Any],
    link_mode: str = 'inline',
) -> Optional[Tuple[str, str]]:
    """
    Usa o Ollama local (se estiver ligado) para redigir uma chamada 100% natural,
    sem clichês e sem cara de bot. Retorna (post_sem_url, reply_text) ou None.
    """
    ollama_cfg = settings.get('ollama') or {}
    base_url = (ollama_cfg.get('base_url') or 'http://localhost:11434').rstrip('/')
    model = ollama_cfg.get('model') or 'gemma4:12b'

    try:
        ping = requests.get(f"{base_url}/api/tags", timeout=2.5)
        if ping.status_code != 200:
            return None
    except Exception:
        return None

    style_guides = {
        'editorial_direto': (
            "Estilo: comentário editorial direto e objetivo (como um jornalista de tecnologia compartilhando sua própria matéria). "
            "Comece com uma frase forte e concreta sobre o tema, sem emoji no início. Use no máximo 1 hashtag no final ou nenhuma."
        ),
        'pergunta_reflexiva': (
            "Estilo: abra com uma pergunta inteligente e direta que faça o leitor pensar sobre o impacto prático da notícia, "
            "seguida de 1 frase curta de contexto. Sem emoji de sirene. No máximo 1 hashtag."
        ),
        'fato_concreto': (
            "Estilo: destaque um detalhe técnico, número ou consequência real do artigo em 2 frases curtas e claras. "
            "Tom informativo, humano e sem exageros de marketing. 0 ou 1 hashtag."
        ),
        'comentario_enxuto': (
            "Estilo: post bem enxuto e espontâneo (1 a 2 frases curtas), como se você estivesse comentando a notícia rapidamente no X. "
            "Sem emojis e sem hashtags."
        ),
    }

    title = item.get('title') or ''
    excerpt = _strip_html(item.get('excerpt') or '')
    body_sample = _strip_html(item.get('content') or '')[:900]
    cat = item.get('category_name') or 'Tecnologia'

    max_body_chars = 215 if link_mode == 'inline' else 245

    prompt = (
        f"Você é Riccardo Malfer, editor do portal Um Futuro Próximo.\n"
        f"Escreva UM único post para o X (Twitter) divulgando esta matéria sua.\n\n"
        f"TÍTULO: {title}\n"
        f"CATEGORIA: {cat}\n"
        f"RESUMO: {excerpt}\n"
        f"TRECHO: {body_sample}\n\n"
        f"DIRETRIZ DE ESTILO:\n{style_guides.get(style, style_guides['editorial_direto'])}\n\n"
        f"REGRAS OBRIGATÓRIAS:\n"
        f"- Escreva em português do Brasil natural, fluido e humano.\n"
        f"- NÃO inclua a URL/link (eu vou anexar o link depois).\n"
        f"- NÃO use '🚨', '👉 Leia completo', '👇', 'Confira!', 'Descubra como', 'Choque sísmico', 'Ponto de inflexão' ou clichês de IA.\n"
        f"- NÃO coloque aspas envolvendo o post inteiro e NÃO explique nada antes ou depois.\n"
        f"- Máximo rigoroso de {max_body_chars} caracteres.\n"
        f"Retorne APENAS o texto do post."
    )

    try:
        r = requests.post(
            f"{base_url}/api/generate",
            json={
                'model': model,
                'prompt': prompt,
                'stream': False,
                'options': {
                    'temperature': 0.85,
                    'num_predict': 180,
                },
            },
            timeout=35,
        )
        if r.status_code != 200:
            return None
        raw = (r.json().get('response') or '').strip()
        # Remove eventuais blocos markdown ou aspas externas
        raw = re.sub(r'^```[a-z]*\s*', '', raw).rstrip('`').strip()
        if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
            raw = raw[1:-1].strip()
        # Remove eventual URL alucinada
        raw = URL_RE.sub('', raw).strip()
        # Remove sirene/boilerplates se o modelo insistiu
        raw = raw.replace('🚨', '').replace('👉', '').replace('👇', '').strip()
        raw = re.sub(r'\n{3,}', '\n\n', raw)

        if len(raw) < 25:
            return None
        if len(raw) > max_body_chars:
            raw = _truncate_clean(raw, max_body_chars)

        reply_lead = random.choice([
            "Matéria completa no portal:",
            "Análise completa com os detalhes técnicos:",
            "Texto completo aqui:",
            "Para quem quiser aprofundar:",
        ])
        return raw, f"{reply_lead} {item['article_url']}"
    except Exception as e:
        logger.debug("Ollama indisponível para copy orgânica (%s), usando fallback humano.", e)
        return None


def _compose_deterministic_human(
    item: Dict[str, Any],
    style: str,
    link_mode: str = 'inline',
) -> Tuple[str, str]:
    """Fallback determinístico com variação real de estrutura (sem repetir o mesmo template)."""
    title = (item.get('title') or '').replace('(Muse)', '').strip()
    sents = _extract_clean_sentences(item)
    first_sent = sents[0] if sents else ''
    cat_slug = item.get('category_slug') or 'inteligencia-artificial'
    cat_tags = CATEGORY_HASHTAGS.get(cat_slug, ['#IA', '#Tecnologia'])
    tag_one = cat_tags[0]

    # Para vídeos Muse que já têm texto autoral natural
    if item.get('kind') == 'muse' and item.get('prepared_x_no_link'):
        base = item['prepared_x_no_link'].strip()
        base = _truncate_clean(base, 210 if link_mode == 'inline' else 245)
        reply = f"Mais análises no portal: {item['article_url']}"
        return base, reply

    # Quebra título em parte principal + subtítulo se houver ':'
    if ':' in title:
        lead_part, sub_part = [p.strip() for p in title.split(':', 1)]
    else:
        lead_part, sub_part = title, ''

    if style == 'editorial_direto':
        body = first_sent or sub_part
        if body and body.lower() not in lead_part.lower():
            text = f"{lead_part}.\n\n{_truncate_clean(body, 145)}"
        else:
            text = _truncate_clean(title, 195)
        if random.random() < 0.6:
            text = f"{text}\n\n{tag_one}"

    elif style == 'pergunta_reflexiva':
        question = lead_part if lead_part.endswith('?') else f"{lead_part} — o que muda na prática?"
        detail = _truncate_clean(first_sent or sub_part, 130)
        text = f"{question}\n\n{detail}" if detail else question

    elif style == 'fato_concreto':
        opener = random.choice([
            "Ponto importante:",
            "Vale acompanhar de perto:",
            "Resumo técnico:",
            "O que chama atenção aqui:",
        ])
        core = _truncate_clean(first_sent or title, 155)
        text = f"{opener} {core}"
        if random.random() < 0.5:
            text = f"{text} {tag_one}"

    else:  # comentario_enxuto
        short_lead = _truncate_clean(title, 165)
        tail = random.choice([
            "Escrevi os detalhes no portal.",
            "Análise completa no ar.",
            "Vale a leitura se você acompanha o setor.",
            "",
        ])
        text = f"{short_lead}\n\n{tail}".strip() if tail else short_lead

    max_body = 215 if link_mode == 'inline' else 245
    if len(text) > max_body:
        text = _truncate_clean(text, max_body)

    reply_lead = random.choice([
        "Link da matéria completa:",
        "Análise completa no portal:",
        "Texto na íntegra:",
        "Para ler completo:",
    ])
    return text, f"{reply_lead} {item['article_url']}"


def compose_organic_post(
    item: Dict[str, Any],
    style: str,
    settings: Dict[str, Any],
    link_mode: str = 'inline',
    use_ai: bool = True,
) -> Dict[str, str]:
    """
    Gera o texto final (respeitando rigorosamente 280 chars ponderados do X)
    com variação editorial natural.
    """
    res = _compose_with_ollama(item, style, settings, link_mode=link_mode) if use_ai else None
    if res is None:
        body_text, reply_text = _compose_deterministic_human(item, style, link_mode=link_mode)
        generator_used = 'deterministic_human'
    else:
        body_text, reply_text = res
        generator_used = 'ollama_organic'

    article_url = item.get('article_url') or 'https://umfuturoproximo.com.br'

    if link_mode == 'reply':
        main_text = body_text
        if x_weighted_length(main_text) > 275:
            main_text = _truncate_clean(main_text, 270)
        return {
            'style': style,
            'generator': generator_used,
            'main_text': main_text,
            'reply_text': reply_text,
            'weighted_len': x_weighted_length(main_text),
        }

    # Modo inline: anexa a URL de forma natural (variando se usa prefixo curto ou URL limpa)
    if item.get('kind') == 'muse':
        cta_prefix = random.choice(['', '', 'Mais no portal: ', 'Portal: '])
    else:
        cta_prefix = random.choice([
            '',
            '',
            'Leia no portal: ',
            'Matéria completa: ',
            'Análise completa: ',
        ])
    url_line = f"{cta_prefix}{article_url}"
    main_text = f"{body_text}\n\n{url_line}".strip()

    # Garante limite estrito de 280 chars do X (URL = 23 chars)
    if x_weighted_length(main_text) > 278:
        overflow = x_weighted_length(main_text) - 274
        body_trimmed = _truncate_clean(body_text, max(40, len(body_text) - overflow))
        main_text = f"{body_trimmed}\n\n{url_line}".strip()

    return {
        'style': style,
        'generator': generator_used,
        'main_text': main_text,
        'reply_text': '',
        'weighted_len': x_weighted_length(main_text),
    }


# ---------------------------------------------------------------------------
# 4. Resolução de Mídia (Card nativo / Imagem editorial / Vídeo MP4)
# ---------------------------------------------------------------------------

def _ensure_x_compatible_image(src_path: Path, slug: str) -> Path:
    """Garante formato JPG/PNG amplamente aceito pelo uploader do X.com (converte WEBP se necessário)."""
    if src_path.suffix.lower() in ('.jpg', '.jpeg', '.png'):
        return src_path
    try:
        from PIL import Image
        X_COVERS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        h = hashlib.md5(str(src_path).encode('utf-8')).hexdigest()[:8]
        out_jpg = X_COVERS_CACHE_DIR / f"{slug[:48]}_{h}.jpg"
        if not out_jpg.exists():
            with Image.open(src_path) as im:
                im.convert('RGB').save(out_jpg, format='JPEG', quality=92)
        return out_jpg
    except Exception:
        return src_path


def _download_article_image(image_url: str, slug: str) -> Optional[Path]:
    if not image_url:
        return None
    raw = image_url.strip()

    # 1. Caminho relativo do portal Next.js (ex.: /images/covers/saude-biotec-3.webp -> public/images/covers/...)
    if raw.startswith('/'):
        local_pub = BASE_DIR / 'public' / raw.lstrip('/')
        if local_pub.exists() and local_pub.stat().st_size > 2048:
            return _ensure_x_compatible_image(local_pub, slug)
        raw = f"https://umfuturoproximo.com.br{raw}"

    if not raw.startswith('http'):
        return None

    X_COVERS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(urlparse(raw).path).suffix.lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
        ext = '.jpg'
    h = hashlib.md5(raw.encode('utf-8')).hexdigest()[:8]
    dest = X_COVERS_CACHE_DIR / f"{slug[:48]}_{h}{ext}"
    if dest.exists() and dest.stat().st_size > 2048:
        return _ensure_x_compatible_image(dest, slug)
    try:
        r = requests.get(
            raw,
            timeout=15,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/134.0.0.0'},
        )
        r.raise_for_status()
        if len(r.content) < 2048:
            return None
        dest.write_bytes(r.content)
        return _ensure_x_compatible_image(dest, slug)
    except Exception as e:
        logger.debug("Não foi possível baixar imagem editorial de '%s': %s", slug, e)
        return None


def resolve_post_media(
    item: Dict[str, Any],
    media_mode: str = 'auto',
    slot_index: int = 0,
    link_mode: str = 'inline',
) -> Tuple[Optional[Path], str]:
    """
    Resolve qual mídia anexar:
    - 'card': sem anexo (o X renderiza o card OpenGraph do portal — super natural!)
    - 'image': anexa imagem editorial limpa do artigo (ou capa local)
    - 'video': anexa o MP4 local se existir (fallback para image/card)
    - 'auto': varia organicamente no lote (ex.: alterna foto editorial e card de link;
      em link_mode='reply' ou itens Muse, sempre tenta imagem/vídeo para o post não ficar vazio).
    """
    mode = (media_mode or 'auto').lower()

    if item.get('kind') == 'muse':
        if item.get('video_path') and Path(item['video_path']).exists():
            return Path(item['video_path']), 'video'
        return None, 'none'

    if mode == 'card':
        return None, 'link_card'

    if mode == 'video':
        if item.get('video_path') and Path(item['video_path']).exists():
            return Path(item['video_path']), 'video'
        # fallback para imagem editorial
        img = _download_article_image(item.get('image_url') or '', item['slug'])
        if img:
            return img, 'image'
        if item.get('cover_path') and Path(item['cover_path']).exists():
            return Path(item['cover_path']), 'image'
        return None, 'link_card'

    if mode == 'image':
        img = _download_article_image(item.get('image_url') or '', item['slug'])
        if img:
            return img, 'image'
        if item.get('cover_path') and Path(item['cover_path']).exists():
            return Path(item['cover_path']), 'image'
        return None, 'link_card'

    # mode == 'auto': mistura natural (para parecer editorial real e não feed padronizado)
    if link_mode == 'inline' and slot_index % 3 == 1:
        # 1 em cada 3 posts sobe como link card limpo do portal
        return None, 'link_card'

    img = _download_article_image(item.get('image_url') or '', item['slug'])
    if img:
        return img, 'image'
    if item.get('cover_path') and Path(item['cover_path']).exists():
        return Path(item['cover_path']), 'image'
    return None, 'link_card'


# ---------------------------------------------------------------------------
# 5. Publicação Nativa no X.com via Chrome (com cadência humana)
# ---------------------------------------------------------------------------

def _warmup_home_feed(cdp: NativeChromeCDP) -> None:
    """Breve navegação natural na home antes de compor o post."""
    print("☕ Aquecendo sessão na timeline inicial (comportamento natural)...")
    cdp.navigate('https://x.com/home')
    pause_if_human_verification_needed(cdp, context='home')
    time.sleep(random.uniform(2.2, 4.5))
    cdp.human_scroll(delta_y=random.randint(320, 680))
    time.sleep(random.uniform(1.8, 3.8))
    cdp.human_scroll(delta_y=-random.randint(350, 720))
    time.sleep(random.uniform(1.2, 2.5))


def _find_visible_composer_box(cdp: NativeChromeCDP, is_reply: bool = False) -> Optional[Dict[str, float]]:
    """Localiza o campo de composição visível (suporta X 2026 <textarea> e legado [data-testid])."""
    return cdp.eval_js(
        f"""(() => {{
            const isReply = {json.dumps(is_reply)};
            const root = document.querySelector('[role="dialog"]') || document;
            const selectors = isReply
                ? [
                    '[data-testid="tweetTextarea_0"]',
                    'textarea[aria-label*="reply" i]',
                    'textarea[aria-label*="resposta" i]',
                    'textarea[placeholder*="reply" i]',
                    'textarea[placeholder*="resposta" i]',
                    'textarea',
                ]
                : [
                    '[data-testid="tweetTextarea_0"]',
                    'textarea[aria-label="What\\'s happening?"]',
                    'textarea[aria-label*="acontecendo" i]',
                    'textarea[aria-label*="Post text" i]',
                    'textarea[placeholder*="What\\'s happening" i]',
                    'textarea[placeholder*="acontecendo" i]',
                    'textarea',
                ];
            for (const sel of selectors) {{
                const els = Array.from(root.querySelectorAll(sel));
                for (const el of els) {{
                    const r = el.getBoundingClientRect();
                    if (r.width >= 50 && r.height >= 12) {{
                        el.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
                        const r2 = el.getBoundingClientRect();
                        return {{ x: r2.left, y: r2.top, width: r2.width, height: r2.height, tag: el.tagName }};
                    }}
                }}
            }}
            return null;
        }})()""",
        await_promise=False,
    )


def _find_visible_submit_button(cdp: NativeChromeCDP, is_reply: bool = False) -> Optional[Dict[str, Any]]:
    """Localiza o botão de envio (Post / Postar / Reply / Responder) visível no compositor ativo."""
    return cdp.eval_js(
        f"""(() => {{
            const isReply = {json.dumps(is_reply)};
            const root = document.querySelector('[role="dialog"]') || document;
            const testIds = ['[data-testid="tweetButton"]', '[data-testid="tweetButtonInline"]'];
            for (const sel of testIds) {{
                const b = root.querySelector(sel);
                if (b) {{
                    const r = b.getBoundingClientRect();
                    if (r.width > 20 && r.height > 15) {{
                        return {{
                            x: r.left, y: r.top, width: r.width, height: r.height,
                            disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true',
                            text: (b.innerText || '').trim(),
                        }};
                    }}
                }}
            }}
            const reLabel = isReply ? /^(Reply|Responder)$/i : /^(Post|Postar|Publish|Publicar)$/i;
            const btns = Array.from(root.querySelectorAll('button'));
            for (const b of btns) {{
                const txt = (b.innerText || '').trim();
                const aria = (b.getAttribute('aria-label') || '').trim();
                if (!reLabel.test(txt) && !reLabel.test(aria)) continue;
                const r = b.getBoundingClientRect();
                if (r.width > 20 && r.height > 15) {{
                    return {{
                        x: r.left, y: r.top, width: r.width, height: r.height,
                        disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true',
                        text: txt || aria,
                    }};
                }}
            }}
            return null;
        }})()""",
        await_promise=False,
    )


def _wait_for_media_upload_complete(cdp: NativeChromeCDP, is_video: bool = False) -> None:
    """Aguarda a mídia anexada aparecer no preview e o botão Post ficar habilitado."""
    timeout = 180.0 if is_video else 45.0
    print(f"   ⏳ Aguardando upload da mídia no X.com ({'vídeo' if is_video else 'imagem'})...")
    deadline = time.time() + timeout
    time.sleep(2.0)

    while time.time() < deadline:
        status = cdp.eval_js(
            """(() => {
                const root = document.querySelector('[role="dialog"]') || document;
                const hasPreview = !!(
                    root.querySelector('[data-testid="attachments"]') ||
                    root.querySelector('img[src^="blob:"], video[src^="blob:"], video') ||
                    root.querySelector('button[aria-label*="Remove" i], button[aria-label*="Remover" i]')
                );
                const uploading = !!root.querySelector('[role="progressbar"]');
                let btn = root.querySelector('[data-testid="tweetButton"], [data-testid="tweetButtonInline"]');
                if (!btn) {
                    btn = Array.from(root.querySelectorAll('button')).find(b => /^(Post|Postar|Publish|Publicar)$/i.test((b.innerText || '').trim()));
                }
                const disabled = btn ? (!!btn.disabled || btn.getAttribute('aria-disabled') === 'true') : true;
                return { hasPreview, uploading, disabled };
            })()""",
            await_promise=False,
        ) or {}
        if status.get('hasPreview') and not status.get('uploading') and not status.get('disabled'):
            time.sleep(random.uniform(1.2, 2.4))
            return
        time.sleep(1.5)

    logger.warning("Timeout parcial aguardando preview de mídia; verificando botão de envio.")


def _fetch_latest_tweet_url(
    cdp: NativeChromeCDP,
    handle: str,
    expected_snippet: str = '',
    known_tweet_ids: Optional[set] = None,
) -> str:
    """Após publicar, busca o link real do tweet recém-enviado (ignorando tweets antigos/fixados)."""
    clean_handle = handle.strip().lstrip('@')
    known_list = list(known_tweet_ids or set())
    try:
        toast_href = cdp.eval_js(
            """(() => {
                const toast = document.querySelector('[data-testid="toast"] a[href*="/status/"], [role="alert"] a[href*="/status/"]');
                return toast ? toast.getAttribute('href') : '';
            })()""",
            await_promise=False,
        )
        if toast_href:
            full_toast = toast_href if toast_href.startswith('http') else f"https://x.com{toast_href}"
            tid = _extract_tweet_id_from_url(full_toast)
            if tid and tid not in (known_tweet_ids or set()):
                return full_toast
    except Exception:
        pass

    # Checa o topo do perfil (com 1 retry breve caso o X leve alguns segundos para indexar)
    norm_expected = _normalize_text(expected_snippet)[:40]
    for attempt in range(2):
        try:
            cdp.navigate(f"https://x.com/{clean_handle}")
            cdp.wait_for_selector('article', timeout=12.0)
            time.sleep(random.uniform(1.8, 2.8))
            found = cdp.eval_js(
                f"""(() => {{
                    const handle = {json.dumps(clean_handle.lower())};
                    const expected = {json.dumps(norm_expected)};
                    const known = new Set({json.dumps(known_list)});
                    const arts = Array.from(document.querySelectorAll('article')).slice(0, 6);
                    let firstNew = '';
                    for (const a of arts) {{
                        const lnks = Array.from(a.querySelectorAll('a[href*="/status/"]'));
                        let m = null;
                        for (const l of lnks) {{
                            const href = l.getAttribute('href') || '';
                            const mm = href.match(/^\\/([^\\/]+)\\/status\\/(\\d+)/);
                            if (mm) {{ m = mm; break; }}
                        }}
                        if (!m || m[1].toLowerCase() !== handle) continue;
                        const tid = m[2];
                        if (known.has(tid)) continue;
                        const fullUrl = 'https://x.com/' + m[1] + '/status/' + tid;
                        if (!firstNew) firstNew = fullUrl;
                        const txt = (a.innerText || '').toLowerCase();
                        if (expected && txt.includes(expected.slice(0, 18))) {{
                            return fullUrl;
                        }}
                    }}
                    return firstNew;
                }})()""",
                await_promise=False,
            )
            if found:
                return str(found)
        except Exception:
            pass
        if attempt == 0:
            time.sleep(3.0)
    return ''


def publish_single_post_via_chrome(
    cdp: NativeChromeCDP,
    text: str,
    handle: str = 'umfuturoproximo',
    media_path: Optional[Path] = None,
    reply_text: str = '',
    known_tweet_ids: Optional[set] = None,
) -> Dict[str, Any]:
    """Compõe e publica UM post no X.com usando interações nativas do Chrome."""
    # Abre o compositor de forma natural (botão lateral /compose/post ou navegação)
    clicked_nav = (
        cdp.human_click_selector('[data-testid="SideNav_NewTweet_Button"]', timeout=2.0)
        or cdp.human_click_selector('a[href="/compose/post"]', timeout=3.0)
    )
    if not clicked_nav:
        cdp.navigate('https://x.com/compose/post')
    else:
        time.sleep(random.uniform(1.0, 1.9))

    pause_if_human_verification_needed(cdp, context='compositor')

    box = None
    deadline_box = time.time() + 15.0
    while time.time() < deadline_box:
        box = _find_visible_composer_box(cdp, is_reply=False)
        if box:
            break
        time.sleep(0.5)

    if not box:
        cdp.navigate('https://x.com/compose/post')
        time.sleep(2.0)
        box = _find_visible_composer_box(cdp, is_reply=False)
    if not box:
        raise RuntimeError("Campo de texto do X.com não apareceu. Verifique se está logado.")

    # Clica no editor e digita com ritmo humano
    cdp.human_click_point(
        box['x'] + box['width'] * random.uniform(0.25, 0.65),
        box['y'] + box['height'] * random.uniform(0.30, 0.70),
    )
    time.sleep(random.uniform(0.5, 1.1))
    cdp.clear_focused_editor()
    time.sleep(random.uniform(0.3, 0.7))

    print("   ⌨️  Digitando texto com cadência natural...")
    cdp.human_type(text)
    time.sleep(random.uniform(1.4, 2.8))

    media_attached = 'link_card'
    if media_path and Path(media_path).exists():
        ext = Path(media_path).suffix.lower()
        is_video = ext in ('.mp4', '.mov', '.webm')
        uploaded = (
            cdp.upload_file_to_input('[role="dialog"] input[type="file"]', Path(media_path))
            or cdp.upload_file_to_input('input[data-testid="fileInput"]', Path(media_path))
            or cdp.upload_file_to_input('input[type="file"]', Path(media_path))
        )
        if uploaded:
            _wait_for_media_upload_complete(cdp, is_video=is_video)
            media_attached = 'video' if is_video else 'image'
        else:
            logger.warning("Não localizei input de arquivo no compositor; publicando sem anexo.")
    else:
        # Aguarda o X gerar o card de preview do link
        time.sleep(random.uniform(2.5, 4.2))

    # Pausa breve simulando leitura final antes de clicar em Postar
    time.sleep(random.uniform(1.8, 3.8))

    btn_info = _find_visible_submit_button(cdp, is_reply=False)
    if not btn_info or btn_info.get('disabled'):
        raise RuntimeError(
            "Botão de publicar está desabilitado ou não encontrado no X.com "
            "(verifique limite de 280 caracteres ou upload na janela do Chrome)."
        )

    print("   🚀 Clicando em Postar...")
    cdp.human_click_point(
        btn_info['x'] + btn_info['width'] * random.uniform(0.30, 0.70),
        btn_info['y'] + btn_info['height'] * random.uniform(0.30, 0.70),
    )

    # Aguarda confirmação de envio (modal fecha ou textarea esvazia)
    deadline = time.time() + 25.0
    sent_ok = False
    while time.time() < deadline:
        check = cdp.eval_js(
            """(() => {
                const toast = document.querySelector('[data-testid="toast"], [role="alert"]');
                const toastTxt = toast ? (toast.innerText || '') : '';
                const dialog = document.querySelector('[role="dialog"]');
                const dialogHasTextarea = !!(dialog && dialog.querySelector('textarea, [data-testid="tweetTextarea_0"]'));
                const ta = document.querySelector('textarea[aria-label="What\\'s happening?"], textarea[aria-label*="acontecendo" i], [data-testid="tweetTextarea_0"]');
                const val = ta ? ((ta.value !== undefined ? ta.value : ta.innerText) || '').trim() : '';
                return { toastTxt, dialogHasTextarea, inlineEmpty: val.length === 0 };
            })()""",
            await_promise=False,
        ) or {}
        if check.get('toastTxt') or (not check.get('dialogHasTextarea') and check.get('inlineEmpty')):
            sent_ok = True
            break
        time.sleep(0.8)

    if not sent_ok:
        pause_if_human_verification_needed(cdp, context='após clicar em postar')

    time.sleep(random.uniform(2.0, 3.5))
    tweet_url = _fetch_latest_tweet_url(
        cdp,
        handle=handle,
        expected_snippet=text[:45],
        known_tweet_ids=known_tweet_ids,
    )
    tweet_id = ''
    if tweet_url:
        m = re.search(r'/status/(\d+)', tweet_url)
        if m:
            tweet_id = m.group(1)

    # Resposta com link (se modo reply)
    reply_sent = False
    if reply_text and tweet_url:
        wait_reply = random.uniform(16.0, 32.0)
        print(f"   💬 Modo thread: aguardando {wait_reply:.0f}s antes de responder com o link...")
        time.sleep(wait_reply)
        cdp.navigate(tweet_url)
        time.sleep(random.uniform(1.8, 3.2))
        rbox = _find_visible_composer_box(cdp, is_reply=True)
        if rbox:
            cdp.human_click_point(
                rbox['x'] + rbox['width'] * random.uniform(0.25, 0.65),
                rbox['y'] + rbox['height'] * random.uniform(0.30, 0.70),
            )
            time.sleep(random.uniform(0.5, 1.0))
            cdp.human_type(reply_text)
            time.sleep(random.uniform(1.5, 2.8))
            rbtn = _find_visible_submit_button(cdp, is_reply=True)
            if rbtn and not rbtn.get('disabled'):
                cdp.human_click_point(
                    rbtn['x'] + rbtn['width'] * random.uniform(0.30, 0.70),
                    rbtn['y'] + rbtn['height'] * random.uniform(0.30, 0.70),
                )
                reply_sent = True
                time.sleep(random.uniform(2.0, 3.5))

    return {
        'tweet_url': tweet_url,
        'tweet_id': tweet_id,
        'media_attached': media_attached,
        'reply_sent': reply_sent,
        'published_at': datetime.now().isoformat(),
    }


def _human_countdown(seconds: int, cdp: Optional[NativeChromeCDP] = None) -> None:
    """Espera entre posts com contagem regressiva limpa no terminal e leve atividade natural."""
    if seconds <= 0:
        return
    halfway = seconds // 2
    did_glance = False
    print(f"\n⏳ Pausa orgânica de {seconds // 60}m {seconds % 60:02d}s antes do próximo artigo (para não parecer robô)...")
    remaining = seconds
    while remaining > 0:
        mins, secs = divmod(remaining, 60)
        print(f"\r   ⏱️  Próximo post em {mins:02d}:{secs:02d}  (Ctrl+C para encerrar com segurança) ", end='', flush=True)
        step = min(5, remaining)
        time.sleep(step)
        remaining -= step

        # Uma rolagem leve na home no meio da pausa (comportamento natural)
        if cdp is not None and not did_glance and remaining <= halfway and seconds >= 60:
            did_glance = True
            try:
                if 'x.com/home' not in cdp.current_url().lower():
                    cdp.navigate('https://x.com/home')
                cdp.human_scroll(delta_y=random.randint(350, 750))
            except Exception:
                pass
    print("\r   ✅ Pausa concluída! Seguindo para o próximo artigo.                         ")


def _try_update_google_sheet_x(settings: Dict[str, Any], slug: str, x_url: str) -> None:
    """Atualiza colunas N:O da planilha Google Sheets (best-effort, não interrompe se falhar)."""
    try:
        from ..auth import get_credentials
        from .pipeline_social import SocialSheetsTracker

        creds = get_credentials()
        tracker = SocialSheetsTracker(creds)
        rows = tracker.read_rows_by_slug(settings.get('sources') or [])
        sr = rows.get(slug)
        if sr:
            tracker.update_social_status(sr, x_status='Sim', x_url=x_url or 'Manual (Chrome)')
    except Exception as e:
        logger.debug("Planilha Google Sheets não atualizada para '%s' (ignorado): %s", slug, e)


def publish_batch_to_x(
    settings_path: Optional[str] = None,
    batch_size: int = 3,
    min_delay: int = 180,
    max_delay: int = 420,
    media_mode: str = 'auto',
    link_mode: str = 'inline',
    order: str = 'newest',
    include_muse: bool = True,
    use_ai: bool = True,
    dry_run: bool = False,
    auto_confirm: bool = False,
    skip_scrape: bool = True,
    max_scrolls: int = 28,
    port: int = DEFAULT_DEBUG_PORT,
    profile_dir: Optional[Path] = None,
    only_slugs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Fluxo completo ponta a ponta:
    1. Abre/conecta ao Chrome nativo (se não for dry-run offline) e garante login manual.
    2. Audita o perfil @umfuturoproximo contra os artigos do blog e sincroniza o histórico.
    3. Seleciona até `batch_size` (padrão 3) artigos pendentes e gera textos humanos variados.
    4. Exibe prévia para aprovação (a menos que `auto_confirm=True` ou `dry_run=True`).
    5. Publica um por um com cadência humana e intervalos aleatórios, salvando cada post imediatamente.
    """
    settings = load_settings(settings_path)
    social_cfg = settings.get('social') or {}
    x_handle = (social_cfg.get('x_handle') or '@umfuturoproximo').strip()

    cdp: Optional[NativeChromeCDP] = None
    need_browser_before_preview = not skip_scrape

    try:
        if need_browser_before_preview:
            cdp = NativeChromeCDP(profile_dir=profile_dir or CHROME_PROFILE_DIR, port=port)
            cdp.launch_or_attach(start_url='https://x.com/home')
            ensure_logged_in(cdp, expected_handle=x_handle.lstrip('@'))

        audit = evaluate_x_status(
            settings_path=settings_path,
            cdp=None if skip_scrape else cdp,
            max_scrolls=max_scrolls,
            include_muse=include_muse,
            sync_found_to_history=True,
            sync_to_supabase=not dry_run,
            order=order,
        )

        pending: List[Dict[str, Any]] = audit['_pending_full']
        if only_slugs:
            wanted = {s.strip().lower() for s in only_slugs if s.strip()}
            pending = [p for p in pending if p['slug'].lower() in wanted]

        selected = pending[: max(1, int(batch_size))]

        if not selected:
            print("\n🎉 Parabéns! Todos os artigos avaliados já estão publicados no X.com!")
            return {'audit': audit, 'selected': 0, 'published': 0, 'results': []}

        # Sorteia estilos distintos para os itens do lote (sem repetir o estilo consecutivo)
        styles_pool = list(EDITORIAL_STYLES)
        random.shuffle(styles_pool)

        prepared_batch: List[Dict[str, Any]] = []
        for idx, item in enumerate(selected):
            style = styles_pool[idx % len(styles_pool)]
            copy_data = compose_organic_post(
                item=item,
                style=style,
                settings=settings,
                link_mode=link_mode,
                use_ai=use_ai,
            )
            media_path, media_kind = resolve_post_media(
                item=item,
                media_mode=media_mode,
                slot_index=idx,
                link_mode=link_mode,
            )
            prepared_batch.append({
                'item': item,
                'copy': copy_data,
                'media_path': media_path,
                'media_kind': media_kind,
            })

        total_pending_all = audit['pending_articles_count'] + (audit['pending_muse_count'] if include_muse else 0)
        # Exibe prévia detalhada do lote de 3
        print("\n" + "=" * 72)
        print(f"📝 PRÉVIA DO LOTE ORGÂNICO ({len(prepared_batch)} item(ns)) — {x_handle}")
        print(f"   Pendentes totais na fila: {total_pending_all} "
              f"({audit['pending_articles_count']} artigos + {audit['pending_muse_count']} vídeos Insta/Muse) | "
              f"Intervalo: {min_delay}s–{max_delay}s")
        print("=" * 72)

        for idx, entry in enumerate(prepared_batch, start=1):
            it = entry['item']
            cp = entry['copy']
            media_label = f"{entry['media_kind']} ({entry['media_path'].name})" if entry['media_path'] else entry['media_kind']
            print(f"\n[{idx}/{len(prepared_batch)}] {it['title']}")
            print(f"   Slug:   {it['slug']}")
            print(f"   Estilo: {cp['style']} ({cp['generator']}) | Chars X: {cp['weighted_len']}/280 | Mídia: {media_label}")
            print("   --- Texto ---")
            for line in cp['main_text'].splitlines():
                print(f"   | {line}")
            if cp.get('reply_text'):
                print("   --- 1ª Resposta (Thread) ---")
                print(f"   | {cp['reply_text']}")

        print("\n" + "=" * 72)

        if dry_run:
            print("🧪 Modo DRY-RUN finalizado. Nenhum post foi publicado no X.com.")
            return {'audit': audit, 'selected': len(prepared_batch), 'published': 0, 'results': prepared_batch}

        # Confirmação interativa (permite regenerar textos antes de postar)
        while not auto_confirm:
            ans = input("\n👉 Confirmar publicação deste lote no Chrome? [S]im / [R]egerar textos / [N]ão: ").strip().lower()
            if ans in ('', 's', 'sim', 'y', 'yes'):
                break
            if ans in ('n', 'nao', 'não', 'no'):
                print("❌ Publicação cancelada pelo usuário.")
                return {'audit': audit, 'selected': len(prepared_batch), 'published': 0, 'results': []}
            if ans in ('r', 'regerar'):
                print("\n🔄 Gerando novas variações editoriais...")
                random.shuffle(styles_pool)
                for idx, entry in enumerate(prepared_batch):
                    style = styles_pool[idx % len(styles_pool)]
                    entry['copy'] = compose_organic_post(
                        item=entry['item'],
                        style=style,
                        settings=settings,
                        link_mode=link_mode,
                        use_ai=use_ai,
                    )
                    print(f"\n[{idx + 1}] ({style} | {entry['copy']['weighted_len']}/280c)")
                    for line in entry['copy']['main_text'].splitlines():
                        print(f"   | {line}")

        # Só conecta/abre o Chrome DEPOIS da confirmação (evita queda de WebSocket por espera no prompt)
        if cdp is None:
            cdp = NativeChromeCDP(profile_dir=profile_dir or CHROME_PROFILE_DIR, port=port)
            cdp.launch_or_attach(start_url='https://x.com/home')
            ensure_logged_in(cdp, expected_handle=x_handle.lstrip('@'))
        else:
            cdp.ensure_connected()

        _warmup_home_feed(cdp)

        history = load_social_history()
        queue = load_x_manual_queue()
        known_ids = _collect_known_tweet_ids(history, [])
        results: List[Dict[str, Any]] = []
        published_count = 0

        for idx, entry in enumerate(prepared_batch, start=1):
            it = entry['item']
            cp = entry['copy']
            slug = it['slug']
            print(f"\n📤 [{idx}/{len(prepared_batch)}] Publicando: {it['title']}")

            try:
                cdp.ensure_connected()
                res = publish_single_post_via_chrome(
                    cdp=cdp,
                    text=cp['main_text'],
                    handle=x_handle,
                    media_path=entry['media_path'],
                    reply_text=cp.get('reply_text') or '',
                    known_tweet_ids=known_ids,
                )
                x_url = res.get('tweet_url') or ''
                if res.get('tweet_id'):
                    known_ids.add(res['tweet_id'])
                pub_at = res.get('published_at') or datetime.now().isoformat()

                # Salva imediatamente no histórico local
                h_entry = history.get(slug) or {}
                h_entry.setdefault('title', it['title'])
                h_entry.setdefault('article_url', it['article_url'])
                h_entry['x_status'] = 'published'
                h_entry['x_url'] = x_url
                h_entry['x_tweet_id'] = res.get('tweet_id') or ''
                h_entry['x_media_attached'] = res.get('media_attached') or entry['media_kind']
                h_entry['x_published_at'] = pub_at
                h_entry['x_published_via'] = 'chrome_native_cdp'
                h_entry['x_style_used'] = cp['style']
                history[slug] = h_entry
                save_social_history(history)

                # Atualiza POSTS_X_MANUAL.md, Supabase e Google Sheets
                try:
                    _rebuild_consolidated_x_manual_doc(queue, x_handle=x_handle)
                except Exception:
                    pass
                if x_url:
                    sync_article_social_posts_to_supabase(
                        settings,
                        slug,
                        {'x': {'url': x_url, 'status': 'published', 'published_at': pub_at}},
                    )
                _try_update_google_sheet_x(settings, slug, x_url)

                published_count += 1
                results.append({'slug': slug, 'status': 'published', **res})
                print(f"   ✅ Publicado com sucesso! {x_url or '(URL confirmada no perfil)'}")

            except Exception as err:
                logger.error("❌ Erro ao publicar '%s': %s", slug, err)
                print(f"   ❌ Erro ao publicar '{slug}': {err}")
                results.append({'slug': slug, 'status': 'error', 'error': str(err)})

            # Intervalo humano aleatório entre os posts do lote (apenas após publicação bem-sucedida)
            last_ok = bool(results and results[-1].get('status') == 'published')
            if idx < len(prepared_batch) and last_ok:
                lo = max(10, min(min_delay, max_delay))
                hi = max(lo, max_delay)
                wait_sec = random.randint(lo, hi)
                _human_countdown(wait_sec, cdp=cdp)

        remaining_after = max(0, total_pending_all - published_count)
        print("\n" + "=" * 72)
        print(f"🏁 LOTE FINALIZADO: {published_count}/{len(prepared_batch)} item(ns) publicados no X.com!")
        print(f"   Restam aproximadamente {remaining_after} item(ns) pendentes na fila.")
        print("   A janela do Chrome foi mantida aberta com sua sessão preservada.")
        print("=" * 72 + "\n")

        return {
            'audit': audit,
            'selected': len(prepared_batch),
            'published': published_count,
            'results': results,
        }
    finally:
        if cdp is not None:
            cdp.close_connection(close_browser=False)
