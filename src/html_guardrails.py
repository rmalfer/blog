"""
Guardrails determinísticos de integridade HTML e legibilidade editorial.

Previne bugs de renderização gerados por LLMs (ex.: <h2> fechado com </p> ou </h4>,
</</blockquote> duplicado, <strong>/<b> não fechado ou envolvendo blocos inteiros,
<ul>/<blockquote> abertos até o EOF).
"""

import html as html_lib
import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Tuple

VOID_TAGS = {
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr',
}

HEADING_TAGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
INLINE_FORMAT_TAGS = {'strong', 'b', 'em', 'i', 'a', 'code', 'span', 'u', 'mark', 'small'}
BLOCK_TAGS = {
    'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'ul', 'ol', 'li', 'blockquote', 'div',
    'table', 'thead', 'tbody', 'tr', 'th', 'td',
    'pre', 'figure', 'figcaption', 'section', 'article', 'aside', 'hr',
}

MAX_HEADING_CHARS = 180
MAX_BOLD_BLOCK_CHARS = 220
MAX_BOLD_RATIO = 0.28


def _format_start_tag(tag: str, attrs: List[Tuple[str, Any]], self_closing: bool = False) -> str:
    if not attrs:
        return f"<{tag} />" if self_closing else f"<{tag}>"
    parts = []
    for k, v in attrs:
        if v is None:
            parts.append(k)
        else:
            escaped = html_lib.escape(str(v), quote=True)
            parts.append(f'{k}="{escaped}"')
    attr_str = " ".join(parts)
    return f"<{tag} {attr_str} />" if self_closing else f"<{tag} {attr_str}>"


class _HtmlRepairParser(HTMLParser):
    """Repara tags HTML malformadas, cruzadas ou não fechadas mantendo texto e comentários."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.stack: List[str] = []
        self.out: List[str] = []

    def _close_top(self):
        if self.stack:
            top = self.stack.pop()
            self.out.append(f"</{top}>")

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Any]]):
        t = tag.lower()
        if t in VOID_TAGS:
            self.out.append(_format_start_tag(t, attrs))
            return

        # Antes de abrir um bloco, fecha formatação inline ou headings abertos
        if t in BLOCK_TAGS:
            while self.stack and (
                self.stack[-1] in INLINE_FORMAT_TAGS
                or self.stack[-1] in HEADING_TAGS
                or (self.stack[-1] == 'p' and t != 'br')
            ):
                self._close_top()

            # Evita <li> aninhado diretamente em <li>
            if t == 'li' and self.stack and self.stack[-1] == 'li':
                self._close_top()

            # Se abrir <li> fora de <ul>/<ol>, não inventa lista se já houver uma acima;
            # caso contrário envolve com <ul>
            if t == 'li' and 'ul' not in self.stack and 'ol' not in self.stack:
                self.stack.append('ul')
                self.out.append('<ul>')

        # Evita aninhar tag inline idêntica (ex.: <strong><strong>)
        if t in INLINE_FORMAT_TAGS and self.stack and self.stack[-1] == t:
            return

        self.stack.append(t)
        self.out.append(_format_start_tag(t, attrs))

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Any]]):
        t = tag.lower()
        self.out.append(_format_start_tag(t, attrs, self_closing=True))

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in VOID_TAGS:
            return
        if not self.stack:
            return

        if self.stack[-1] == t:
            self._close_top()
            return

        # Se um heading aberto recebeu fechamento errado (</p>, </h4>, </li>), fecha o heading
        if self.stack[-1] in HEADING_TAGS and t in (HEADING_TAGS | {'p', 'li', 'div', 'strong', 'b', 'span'}):
            self._close_top()
            return

        # Se a tag existe na pilha mais abaixo, fecha as intermediárias até ela
        if t in self.stack:
            while self.stack and self.stack[-1] != t:
                self._close_top()
            if self.stack and self.stack[-1] == t:
                self._close_top()
            return

        # Caso contrário, descarta fechamento órfão (ex.: </li> fora de lista)

    def handle_data(self, data: str):
        self.out.append(data)

    def handle_entityref(self, name: str):
        self.out.append(f"&{name};")

    def handle_charref(self, name: str):
        self.out.append(f"&#{name};")

    def handle_comment(self, data: str):
        self.out.append(f"<!--{data}-->")

    def finish(self) -> str:
        while self.stack:
            self._close_top()
        return "".join(self.out)


def _pre_normalize_html(raw_html: str) -> str:
    """Corrige padrões recorrentes de malformação de LLMs antes do parse estrutural."""
    s = raw_html

    # 1. Corrige fechamentos duplicados como </</p>, </</blockquote>, </</h2>
    s = re.sub(r'</\s*</([a-zA-Z][a-zA-Z0-9]*)\s*>', r'</\1>', s)
    s = s.replace('</>', '</p>')

    # 2. Corrige glitch de token onde <li> virou lixo curto antes de <strong> dentro de <ul>/<ol>
    # Ex.: "</li>\n Lü<strong>Sinergia:</strong> ...</li>"
    s = re.sub(
        r'(</li>\s*)[^<\n]{1,5}?(<strong>)',
        r'\1<li>\2',
        s,
        flags=re.IGNORECASE,
    )

    # 3. Corrige headings fechados com tag trocada na mesma linha (ex.: <h2>Título</h4> ou <h2>Título</p> ou <h2>Título*</li>)
    s = re.sub(
        r'<h([2-4])([^>]*)>([^<\n]{2,220}?)\*?\s*</(?!h\1\b)(?:p|h[1-6]|li|div|strong|b|em|span)>',
        r'<h\1\2>\3</h\1>',
        s,
        flags=re.IGNORECASE,
    )

    # 4. Remove asterisco solto de markdown imediatamente antes de fechar heading
    s = re.sub(r'(<h[2-4][^>]*>[^<]+?)\*\s*(</h[2-4]>)', r'\1\2', s, flags=re.IGNORECASE)

    return s


def _unwrap_excessive_bold(html_text: str) -> str:
    """Remove <strong>/<b> quando envolvem blocos muito longos ou parágrafos inteiros."""
    # Parágrafo inteiro em negrito com > 120 chars de texto
    def _fix_full_para_bold(m: re.Match) -> str:
        attrs = m.group(1) or ''
        inner = m.group(3)
        plain = re.sub(r'<[^>]+>', '', inner).strip()
        if len(plain) > 120:
            return f"<p{attrs}>{inner}</p>"
        return m.group(0)

    html_text = re.sub(
        r'<p([^>]*)>\s*<(strong|b)(?:\s[^>]*)?>([\s\S]*?)</\2>\s*</p>',
        _fix_full_para_bold,
        html_text,
        flags=re.IGNORECASE,
    )

    # Qualquer <strong>/<b> com > MAX_BOLD_BLOCK_CHARS caracteres de texto puro
    def _fix_long_bold(m: re.Match) -> str:
        inner = m.group(2)
        plain = re.sub(r'<[^>]+>', '', inner).strip()
        if len(plain) > MAX_BOLD_BLOCK_CHARS:
            return inner
        return m.group(0)

    html_text = re.sub(
        r'<(strong|b)(?:\s[^>]*)?>([\s\S]*?)</\1>',
        _fix_long_bold,
        html_text,
        flags=re.IGNORECASE,
    )

    return html_text


def sanitize_article_html(raw_html: str) -> str:
    """
    Aplica todos os guardrails determinísticos de reparo no HTML de um artigo:
    - Preserva comentários HTML (como <!-- ufp_meta:... -->).
    - Corrige tags duplicadas/cruzadas (ex.: <h2>...</p>, </</blockquote>).
    - Fecha automaticamente headings/negritos antes de abrir novos blocos.
    - Balanceia tags não fechadas no EOF e descarta fechamentos órfãos.
    - Remove negritos excessivos em parágrafos ou blocos longos.
    """
    if not raw_html or not raw_html.strip():
        return raw_html or ''

    normalized = _pre_normalize_html(raw_html)
    parser = _HtmlRepairParser()
    parser.feed(normalized)
    repaired = parser.finish()
    repaired = _unwrap_excessive_bold(repaired)
    return repaired


class _HtmlAuditParser(HTMLParser):
    """Parser estrito para detectar qualquer malformação estrutural no HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: List[str] = []
        self.mismatched_tags: List[str] = []
        self.unclosed_across_blocks: List[str] = []

    def handle_starttag(self, tag: str, attrs):
        t = tag.lower()
        if t in VOID_TAGS:
            return
        if t in BLOCK_TAGS and self.stack and self.stack[-1] in (HEADING_TAGS | INLINE_FORMAT_TAGS | {'p'}):
            self.unclosed_across_blocks.append(f"<{t}> aberto enquanto <{self.stack[-1]}> ainda estava aberto")
        self.stack.append(t)

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in VOID_TAGS:
            return
        if not self.stack:
            self.mismatched_tags.append(f"Fechamento órfão </{t}> sem tag aberta")
            return
        if self.stack[-1] == t:
            self.stack.pop()
            return
        self.mismatched_tags.append(f"Tag de fechamento incompatível </{t}> (esperado </{self.stack[-1]}>)")
        if t in self.stack:
            while self.stack and self.stack[-1] != t:
                self.stack.pop()
            if self.stack:
                self.stack.pop()


def audit_article_html(raw_html: str) -> Dict[str, Any]:
    """
    Audita estritamente o HTML de um artigo e retorna um relatório determinístico
    para uso no Quality Gate (hard blocks) e em scripts de verificação.
    """
    clean_no_comments = re.sub(r'<!--[\s\S]*?-->', '', raw_html or '')
    parser = _HtmlAuditParser()
    parser.feed(clean_no_comments)

    unclosed_eof = list(parser.stack)
    oversized_headings: List[str] = []
    excessive_bold_blocks: List[str] = []

    for m in re.finditer(r'<(h[2-4])[^>]*>([\s\S]*?)</\1>', clean_no_comments, flags=re.IGNORECASE):
        txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(2))).strip()
        if len(txt) > MAX_HEADING_CHARS:
            oversized_headings.append(f"<{m.group(1).lower()}> com {len(txt)} caracteres")

    bold_chars = 0
    for m in re.finditer(r'<(strong|b)(?:\s[^>]*)?>([\s\S]*?)</\1>', clean_no_comments, flags=re.IGNORECASE):
        txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(2))).strip()
        bold_chars += len(txt)
        if len(txt) > MAX_BOLD_BLOCK_CHARS:
            excessive_bold_blocks.append(f"<{m.group(1).lower()}> com {len(txt)} caracteres")

    plain_total = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', clean_no_comments)).strip()
    total_chars = len(plain_total)
    bold_ratio = round(bold_chars / total_chars, 3) if total_chars > 0 else 0.0

    issues: List[str] = []
    if parser.mismatched_tags:
        issues.append(f"HTML malformado: {parser.mismatched_tags[0]}")
    if parser.unclosed_across_blocks:
        issues.append(f"Tag vazando entre blocos: {parser.unclosed_across_blocks[0]}")
    if unclosed_eof:
        issues.append(f"Tags não fechadas ao fim do artigo: {', '.join(unclosed_eof)}")
    if oversized_headings:
        issues.append(f"Subtítulo gigante ({oversized_headings[0]}) — possível vazamento de heading.")
    if excessive_bold_blocks:
        issues.append(f"Bloco excessivo em negrito ({excessive_bold_blocks[0]}).")
    if total_chars >= 400 and bold_ratio > MAX_BOLD_RATIO:
        issues.append(f"Excesso de negrito no corpo ({round(bold_ratio * 100, 1)}% do texto em negrito).")

    return {
        'is_valid': len(issues) == 0,
        'issues': issues,
        'mismatched_tags': parser.mismatched_tags,
        'unclosed_across_blocks': parser.unclosed_across_blocks,
        'unclosed_eof': unclosed_eof,
        'oversized_headings': oversized_headings,
        'excessive_bold_blocks': excessive_bold_blocks,
        'bold_ratio': bold_ratio,
    }
