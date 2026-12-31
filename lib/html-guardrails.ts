/**
 * Guardrails determinísticos de integridade HTML e legibilidade editorial (Next.js / Admin).
 *
 * Previne vazamento de negrito ou subtítulos (ex.: <h2> fechado com </p> ou </h4>,
 * </</blockquote> duplicado, <strong>/<b> aberto entre blocos ou cobrindo parágrafos inteiros).
 */

const VOID_TAGS = new Set([
  'area',
  'base',
  'br',
  'col',
  'embed',
  'hr',
  'img',
  'input',
  'link',
  'meta',
  'param',
  'source',
  'track',
  'wbr',
]);

const HEADING_TAGS = new Set(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']);
const INLINE_FORMAT_TAGS = new Set([
  'strong',
  'b',
  'em',
  'i',
  'a',
  'code',
  'span',
  'u',
  'mark',
  'small',
]);
const BLOCK_TAGS = new Set([
  'p',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'ul',
  'ol',
  'li',
  'blockquote',
  'div',
  'table',
  'thead',
  'tbody',
  'tr',
  'th',
  'td',
  'pre',
  'figure',
  'figcaption',
  'section',
  'article',
  'aside',
  'hr',
]);

const MAX_BOLD_BLOCK_CHARS = 220;

function preNormalizeHtml(rawHtml: string): string {
  let s = rawHtml;

  // 1. Corrige fechamentos duplicados como </</p>, </</blockquote>, </</h2>
  s = s.replace(/<\/\s*<\/([a-zA-Z][a-zA-Z0-9]*)\s*>/g, '</$1>');
  s = s.replace(/<\/>/g, '</p>');

  // 2. Corrige glitch onde <li> virou texto curto antes de <strong> dentro de lista
  s = s.replace(/(<\/li>\s*)[^<\n]{1,5}?(<strong>)/gi, '$1<li>$2');

  // 3. Corrige headings fechados com tag trocada na mesma linha (ex.: <h2>Título</h4> ou <h2>Título</p>)
  s = s.replace(
    /<h([2-4])([^>]*)>([^<\n]{2,220}?)\*?\s*<\/(?!h\1\b)(?:p|h[1-6]|li|div|strong|b|em|span)>/gi,
    '<h$1$2>$3</h$1>'
  );

  // 4. Remove asterisco solto de markdown antes de fechar heading
  s = s.replace(/(<h[2-4][^>]*>[^<]+?)\*\s*(<\/h[2-4]>)/gi, '$1$2');

  return s;
}

function balanceHtmlTags(html: string): string {
  // Tokeniza preservando comentários HTML (ex.: <!-- ufp_meta:... -->) e tags
  const tokens = html.split(/(<!--[\s\S]*?-->|<\/?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*?)?\/?>)/g);
  const stack: string[] = [];
  const out: string[] = [];

  const closeTop = () => {
    const top = stack.pop();
    if (top) out.push(`</${top}>`);
  };

  for (const token of tokens) {
    if (!token) continue;

    // Comentários e nós de texto passam intactos
    if (token.startsWith('<!--') || !token.startsWith('<')) {
      out.push(token);
      continue;
    }

    const closingMatch = token.match(/^<\/([a-zA-Z][a-zA-Z0-9]*)\s*>$/);
    if (closingMatch) {
      const tag = closingMatch[1].toLowerCase();
      if (VOID_TAGS.has(tag) || stack.length === 0) continue;

      const top = stack[stack.length - 1];
      if (top === tag) {
        closeTop();
        continue;
      }

      // Heading aberto recebendo fechamento errado (</p>, </h4>, </li>): fecha o heading
      if (
        HEADING_TAGS.has(top) &&
        (HEADING_TAGS.has(tag) ||
          tag === 'p' ||
          tag === 'li' ||
          tag === 'div' ||
          tag === 'strong' ||
          tag === 'b' ||
          tag === 'span')
      ) {
        closeTop();
        continue;
      }

      // Se a tag existe mais abaixo na pilha, fecha intermediárias até ela
      if (stack.includes(tag)) {
        while (stack.length > 0 && stack[stack.length - 1] !== tag) {
          closeTop();
        }
        if (stack.length > 0 && stack[stack.length - 1] === tag) {
          closeTop();
        }
      }
      // Fechamentos órfãos são descartados
      continue;
    }

    const openingMatch = token.match(/^<([a-zA-Z][a-zA-Z0-9]*)(\s[^<>]*?)?(\/?)>$/);
    if (!openingMatch) {
      out.push(token);
      continue;
    }

    const tag = openingMatch[1].toLowerCase();
    const isSelfClosing = openingMatch[3] === '/' || VOID_TAGS.has(tag);

    if (isSelfClosing) {
      out.push(token);
      continue;
    }

    if (BLOCK_TAGS.has(tag)) {
      while (stack.length > 0) {
        const top = stack[stack.length - 1];
        if (INLINE_FORMAT_TAGS.has(top) || HEADING_TAGS.has(top) || top === 'p') {
          closeTop();
        } else {
          break;
        }
      }

      if (tag === 'li' && stack[stack.length - 1] === 'li') {
        closeTop();
      }
      if (tag === 'li' && !stack.includes('ul') && !stack.includes('ol')) {
        stack.push('ul');
        out.push('<ul>');
      }
    }

    // Evita aninhamento redundante da mesma tag inline (ex.: <strong><strong>)
    if (INLINE_FORMAT_TAGS.has(tag) && stack[stack.length - 1] === tag) {
      continue;
    }

    stack.push(tag);
    out.push(token);
  }

  while (stack.length > 0) {
    closeTop();
  }

  return out.join('');
}

function unwrapExcessiveBold(html: string): string {
  // Remove negrito quando envolve um parágrafo inteiro longo (> 120 chars)
  let result = html.replace(
    /<p([^>]*)>\s*<(strong|b)(?:\s[^>]*)?>([\s\S]*?)<\/\2>\s*<\/p>/gi,
    (fullMatch, attrs, _tag, inner) => {
      const plain = String(inner).replace(/<[^>]+>/g, '').trim();
      if (plain.length > 120) {
        return `<p${attrs || ''}>${inner}</p>`;
      }
      return fullMatch;
    }
  );

  // Remove <strong>/<b> quando excede MAX_BOLD_BLOCK_CHARS de texto puro
  result = result.replace(
    /<(strong|b)(?:\s[^>]*)?>([\s\S]*?)<\/\1>/gi,
    (fullMatch, _tag, inner) => {
      const plain = String(inner).replace(/<[^>]+>/g, '').trim();
      if (plain.length > MAX_BOLD_BLOCK_CHARS) {
        return inner;
      }
      return fullMatch;
    }
  );

  return result;
}

/**
 * Sanitiza o HTML de um artigo de forma determinística e segura (preservando comentários ufp_meta).
 */
export function sanitizeArticleHtml(rawHtml: string): string {
  if (!rawHtml || !rawHtml.trim()) return rawHtml || '';
  const normalized = preNormalizeHtml(rawHtml);
  const balanced = balanceHtmlTags(normalized);
  return unwrapExcessiveBold(balanced);
}
