"""
Construtor Audiovisual Social — Padrão Agência Editorial Full-Bleed 9:16
(@umfuturoproximonews — Instagram Reels, Feed 4:5 & TikTok).

Arquitetura visual de alta retenção:
- Full-Bleed 9:16 (1080x1920) imersivo com Scrim Cinematográfico suavizado (sem barras pretas chapadas).
- Universal Safe Zone (x: 68..900 | y: 294..1418): 0% de colisão com relógio iOS/Android, abas do TikTok,
  header do Feed do Instagram, botões laterais direitos (Like/Comentários/Salvar) e legendas/dock inferiores.
- Manchete-gancho com destaque semântico em Verde-Esmeralda (#00D66C) + pill minimalista da editoria.
- Marca d'água autoral sutil anti-corte: monograma circular '(U) @umfuturoproximonews' translúcido.
- Revelação progressiva de destaques (1 card glassmorphism compacto por vez: 01/03 -> 02/03 -> 03/03)
  seguida por Toast CTA elegante apenas nos últimos ~2,5s (sem rodapé fixo de propaganda).
- Legendas dinâmicas SubStation Alpha (.ass) com palavra ativa destacada em verde-esmeralda na zona óptica segura.
- Blindagem anti-mute no TikTok: áudio de clipes externos mutado por padrão (duck_original_audio=0.0),
  preservando 100% a voz clonada autoral (Voicebox Qwen3-TTS + faster-whisper).
"""

import asyncio
import io
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .video_extractor import probe_video_info

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PUBLIC_DIR = BASE_DIR / 'public'
OUTPUT_DIR = BASE_DIR / 'data' / 'social' / 'output'

# Paleta oficial 'Um Futuro.Próximo'
COLOR_BG_DARK = (10, 10, 10)          # #0A0A0A
COLOR_CARD_DARK = (20, 22, 21)        # #141615
COLOR_EMERALD = (0, 214, 108)         # #00D66C
COLOR_EMERALD_DARK = (6, 95, 70)      # #065F46
COLOR_WHITE = (255, 255, 255)
COLOR_MUTED = (175, 180, 178)
COLOR_SOFT_GRAY = (225, 228, 226)

# Geometria Universal Safe Zone 9:16 (1080x1920)
VIDEO_W = 1080
VIDEO_H = 1920
SAFE_LEFT = 68
SAFE_RIGHT = 896        # 184px livres à direita (896..1080) para botões do TikTok e Reels
SAFE_WIDTH = SAFE_RIGHT - SAFE_LEFT
SAFE_TOP = 294          # Abaixo do relógio, abas TikTok e header do Feed + dentro do corte 4:5 (285..1635)
SAFE_BOTTOM = 1418      # Acima de @usuário, legenda nativa, botão Promover e dock inferior

CARD_X1 = SAFE_LEFT
CARD_X2 = 896
CARD_Y1 = 1014
CARD_Y2 = 1198

PROGRESS_Y = 1446
# Legenda com largura reduzida e centro deslocado para a esquerda (x=68..844 -> centro=456)
# deixando 236px livres à direita para nunca colidir com os ícones de curtir/salvar/compartilhar do TikTok
SUBTITLE_SAFE_RIGHT = 844
SUBTITLE_POS_X = (SAFE_LEFT + SUBTITLE_SAFE_RIGHT) // 2   # 456px (blindado contra ícones do TikTok)
SUBTITLE_POS_Y = 1338

# Constantes legadas mantidas caso scripts externos importem
HEADER_H = 500
VIEWPORT_Y = 500
VIEWPORT_H = 950
FOOTER_Y = 1450


def _load_font(bold: bool = False, black: bool = False, size: int = 36) -> ImageFont.FreeTypeFont:
    fonts_dir = Path(r'C:\Windows\Fonts')
    if black:
        candidates = ['seguibl.ttf', 'arialbd.ttf', 'bahnschrift.ttf', 'segoeuib.ttf']
    elif bold:
        candidates = ['segoeuib.ttf', 'arialbd.ttf', 'calibrib.ttf']
    else:
        candidates = ['segoeui.ttf', 'arial.ttf', 'calibri.ttf']

    for fname in candidates:
        fpath = fonts_dir / fname
        if fpath.exists():
            try:
                return ImageFont.truetype(str(fpath), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    words = (text or '').split()
    if not words:
        return []
    lines: List[str] = []
    current = words[0]
    for word in words[1:]:
        test = f"{current} {word}"
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = test
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _parse_highlighted_words(headline: str, headline_marked: str = '') -> List[Tuple[str, bool]]:
    """
    Converte uma manchete com marcação '**termo**' em lista de (palavra, is_highlighted).
    Se não houver marcação explícita, destaca automaticamente números/termos técnicos fortes
    ou as 2 palavras finais de maior impacto.
    """
    source = (headline_marked or headline or '').strip()
    if not source:
        return []

    if '**' in source:
        tokens: List[Tuple[str, bool]] = []
        parts = re.split(r'(\*\*[^*]+\*\*)', source)
        for part in parts:
            if not part:
                continue
            is_hi = part.startswith('**') and part.endswith('**') and len(part) > 4
            clean_part = part[2:-2] if is_hi else part
            for w in clean_part.split():
                if tokens and w in ('?', '!', '.', ',', ':', ';'):
                    prev_w, prev_hi = tokens[-1]
                    tokens[-1] = (prev_w + w, prev_hi)
                elif tokens and re.match(r'^[?!.,:;]+$', w):
                    prev_w, prev_hi = tokens[-1]
                    tokens[-1] = (prev_w + w, prev_hi)
                else:
                    tokens.append((w, is_hi))
        # Cola pontuação inicial solta após fechamento de '**' (ex: '**sistema real**?')
        merged: List[Tuple[str, bool]] = []
        for idx_p, part in enumerate(parts):
            if not part:
                continue
            is_hi = part.startswith('**') and part.endswith('**') and len(part) > 4
            clean_part = part[2:-2] if is_hi else part
            if not is_hi and merged and clean_part and clean_part[0] in '?!.,:;':
                punct_match = re.match(r'^([?!.,:;]+)(.*)$', clean_part)
                if punct_match:
                    prev_w, prev_hi = merged[-1]
                    merged[-1] = (prev_w + punct_match.group(1), prev_hi)
                    clean_part = punct_match.group(2)
            for w in clean_part.split():
                merged.append((w, is_hi))
        if any(flag for _, flag in merged):
            return merged

    plain_words = re.sub(r'\*+', '', source).split()
    if not plain_words:
        return []

    tech_pattern = re.compile(
        r'(\d+%?|\bIA\b|\bIAs\b|\bLLMs?\b|\bGPT[-\w.]*|\bClaude\b|\bGemini\b|\bOllama\b|'
        r'\bOpenAI\b|\bLiDAR\b|\bhumanoides?\b|\brobôs?\b|\bUS\$\b|\bGPU\b|\bprodução\b|'
        r'\bSpaceX\b|\bNASA\b|\bStarship\b|\bStarlink\b|\bfoguetes?\b|\bsatélites?\b|\bórbita\b|\bMarte\b|'
        r'\bDNA\b|\bCRISPR\b|\bRNA\b|\bvacinas?\b|\bcélulas?\b|\bcâncer\b|\bAlzheimer\b|\bbiotec\w*)',
        flags=re.I,
    )
    flagged = [bool(tech_pattern.search(w)) for w in plain_words]
    if not any(flagged) and len(plain_words) >= 4:
        flagged[-2] = True
        flagged[-1] = True
    elif sum(flagged) > 4:
        # Mantém no máximo 4 palavras destacadas para preservar sofisticação editorial
        count = 0
        for i, val in enumerate(flagged):
            if val:
                count += 1
                if count > 4:
                    flagged[i] = False

    return list(zip(plain_words, flagged))


def _wrap_styled_words(
    draw: ImageDraw.ImageDraw,
    styled_words: List[Tuple[str, bool]],
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> List[List[Tuple[str, bool]]]:
    if not styled_words:
        return []
    lines: List[List[Tuple[str, bool]]] = []
    curr_line: List[Tuple[str, bool]] = [styled_words[0]]

    for word, is_hi in styled_words[1:]:
        test_str = " ".join(w for w, _ in curr_line) + " " + word
        bbox = draw.textbbox((0, 0), test_str, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            curr_line.append((word, is_hi))
        else:
            lines.append(curr_line)
            curr_line = [(word, is_hi)]
    lines.append(curr_line)
    return lines


def resolve_article_image(article: Dict[str, Any], portal_base_url: str = 'https://umfuturoproximo.com.br') -> Path:
    """Resolve o arquivo local (ou baixa a imagem remota) de capa da matéria."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    img_ref = (article.get('image_url') or '').strip()
    cat_slug = article.get('category_slug') or 'inteligencia-artificial'

    if img_ref.startswith('/'):
        local_path = PUBLIC_DIR / img_ref.lstrip('/').replace('/', os.sep)
        if local_path.exists():
            return local_path

    if img_ref.startswith(('http://', 'https://')):
        if '/images/' in img_ref:
            rel = img_ref.split('/images/', 1)[1]
            local_path = PUBLIC_DIR / 'images' / rel.replace('/', os.sep)
            if local_path.exists():
                return local_path
        try:
            r = requests.get(img_ref, timeout=12)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert('RGB')
            slug = article.get('slug') or 'cover'
            tmp_img = OUTPUT_DIR / slug / 'source_cover.jpg'
            tmp_img.parent.mkdir(parents=True, exist_ok=True)
            im.save(tmp_img, format='JPEG', quality=92)
            return tmp_img
        except Exception as e:
            logger.warning("Falha ao baixar imagem remota '%s': %s", img_ref, e)

    fallback = PUBLIC_DIR / 'images' / 'covers' / f"{cat_slug}-1.webp"
    if fallback.exists():
        return fallback
    any_cover = list((PUBLIC_DIR / 'images' / 'covers').glob('*.webp'))
    if any_cover:
        return any_cover[0]

    slug = article.get('slug') or 'cover'
    generated = OUTPUT_DIR / slug / 'fallback_cover.jpg'
    generated.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (1200, 675), COLOR_CARD_DARK).save(generated, format='JPEG')
    return generated


def _draw_brand_logo(draw: ImageDraw.ImageDraw, x: int, y: int, handle: str = '@umfuturoproximonews'):
    """Desenha o cabeçalho institucional 'UM FUTURO.PRÓXIMO' (usado nos slides 4:5 de carrossel)."""
    draw.rounded_rectangle([x, y, x + 54, y + 54], radius=12, fill=COLOR_EMERALD)
    font_u = _load_font(black=True, size=34)
    ubox = draw.textbbox((0, 0), "U", font=font_u)
    ux = x + (54 - (ubox[2] - ubox[0])) // 2
    uy = y + (54 - (ubox[3] - ubox[1])) // 2 - 4
    draw.text((ux, uy), "U", font=font_u, fill=COLOR_BG_DARK)

    font_brand = _load_font(black=True, size=30)
    tx = x + 68
    ty = y - 2
    p1 = "UM FUTURO"
    draw.text((tx, ty), p1, font=font_brand, fill=COLOR_WHITE)
    w1 = draw.textbbox((0, 0), p1, font=font_brand)[2]
    draw.text((tx + w1, ty), ".", font=font_brand, fill=COLOR_EMERALD)
    wdot = draw.textbbox((0, 0), ".", font=font_brand)[2]
    draw.text((tx + w1 + wdot, ty), "PRÓXIMO", font=font_brand, fill=COLOR_WHITE)

    font_handle = _load_font(bold=True, size=20)
    draw.text((tx, ty + 34), handle, font=font_handle, fill=COLOR_EMERALD)


def _draw_subtle_channel_watermark(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    social_handle: str = '@umfuturoproximonews',
) -> None:
    """
    Desenha a assinatura limpa '@umfuturoproximonews' (sem monograma/círculo U),
    posicionada diretamente acima do card de destaque com contorno suave para leitura em qualquer fundo.
    """
    handle_clean = social_handle if social_handle.startswith('@') else f"@{social_handle}"
    font_wm = _load_font(bold=True, size=24)
    draw.text(
        (x, y),
        handle_clean,
        font=font_wm,
        fill=(255, 255, 255, 236),
        stroke_width=3,
        stroke_fill=(0, 0, 0, 205),
    )


def _build_smooth_editorial_scrim(mode_hint: str = 'animated_reel') -> Image.Image:
    """
    Constrói o gradiente (scrim) cinematográfico 1080x1920 com interpolação cosseno
    e GaussianBlur para zero faixas visíveis (zero banding):
    - Mantém imagem viva no topo (0..280) e centro aberto (580..980).
    - Dá contraste cirúrgico atrás da manchete (290..540) e das legendas/UI inferior (1220..1920).
    """
    alpha_mask = Image.new('L', (VIDEO_W, VIDEO_H), 0)
    ad = ImageDraw.Draw(alpha_mask)

    if mode_hint in ('video_clip', 'google_flow'):
        # Centro ainda mais cristalino para vídeos em movimento real
        keyframes = [
            (0, 125),
            (250, 165),
            (460, 200),
            (585, 28),
            (1140, 28),
            (1260, 175),
            (1520, 225),
            (1920, 245),
        ]
    else:
        keyframes = [
            (0, 115),
            (240, 152),
            (455, 194),
            (650, 82),
            (890, 68),
            (1050, 142),
            (1340, 205),
            (1600, 232),
            (1920, 246),
        ]

    for idx in range(len(keyframes) - 1):
        y0, a0 = keyframes[idx]
        y1, a1 = keyframes[idx + 1]
        span = max(1, y1 - y0)
        for y in range(y0, y1):
            t = (y - y0) / span
            t_smooth = (1.0 - math.cos(t * math.pi)) * 0.5
            a = int(a0 + (a1 - a0) * t_smooth)
            ad.line([(0, y), (VIDEO_W, y)], fill=a)

    alpha_mask = alpha_mask.filter(ImageFilter.GaussianBlur(radius=30))
    scrim = Image.new('RGBA', (VIDEO_W, VIDEO_H), (8, 11, 10, 255))
    scrim.putalpha(alpha_mask)
    return scrim


def render_9x16_frame_overlay(
    headline: str,
    category_name: str,
    dest_png: Path,
    portal_domain: str = 'umfuturoproximo.com.br',
    social_handle: str = '@umfuturoproximonews',
    headline_marked: str = '',
    mode_hint: str = 'animated_reel',
) -> Path:
    """
    Gera o overlay editorial Full-Bleed RGBA 1080x1920 dentro da Universal Safe Zone:
    - Sem barras pretas chapadas, sem header institucional pesado e sem rodapé fixo de portal.
    - Pill minimalista da editoria em y=294px + manchete com destaque semântico esmeralda (#00D66C).
    - Marca d'água autoral sutil anti-corte '(U) @umfuturoproximonews' integrada na cena (y=966px).
    """
    scrim = _build_smooth_editorial_scrim(mode_hint=mode_hint)
    fg = Image.new('RGBA', (VIDEO_W, VIDEO_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg)

    # 1. Pill minimalista da editoria na Safe Zone superior (y = 294px)
    # Sem bolinha lateral: texto 100% centralizado horizontal e verticalmente
    cat_label = (category_name or 'TECNOLOGIA').upper()
    font_cat = _load_font(black=True, size=20)
    cbox = draw.textbbox((0, 0), cat_label, font=font_cat)
    text_w = cbox[2] - cbox[0]
    text_h = cbox[3] - cbox[1]
    cw = text_w + 44
    ch = 44
    cx, cy = SAFE_LEFT, SAFE_TOP
    draw.rounded_rectangle(
        [cx, cy, cx + cw, cy + ch],
        radius=22,
        fill=(10, 16, 14, 212),
        outline=(0, 214, 108, 195),
        width=2,
    )
    tx_cat = cx + (cw - text_w) // 2 - cbox[0]
    ty_cat = cy + (ch - text_h) // 2 - cbox[1]
    draw.text((tx_cat, ty_cat), cat_label, font=font_cat, fill=(*COLOR_EMERALD, 255))

    # 2. Manchete-gancho com destaque esmeralda (x = 68..900, y = 354..545)
    styled_tokens = _parse_highlighted_words(headline, headline_marked=headline_marked)
    chosen_font = _load_font(black=True, size=50)
    styled_lines: List[List[Tuple[str, bool]]] = []

    for fsize in (50, 46, 43, 40, 36):
        f_try = _load_font(black=True, size=fsize)
        wrapped = _wrap_styled_words(draw, styled_tokens, f_try, SAFE_WIDTH)
        if len(wrapped) <= 3:
            chosen_font = f_try
            styled_lines = wrapped
            break
    if not styled_lines:
        chosen_font = _load_font(black=True, size=36)
        styled_lines = _wrap_styled_words(draw, styled_tokens, chosen_font, SAFE_WIDTH)[:4]

    line_h = int(chosen_font.size * 1.24)
    hy = cy + ch + 18
    space_w = draw.textbbox((0, 0), " ", font=chosen_font)[2]

    for row in styled_lines:
        cursor_x = SAFE_LEFT
        for idx_w, (word_txt, is_hi) in enumerate(row):
            color = (*COLOR_EMERALD, 255) if is_hi else (*COLOR_WHITE, 255)
            draw.text((cursor_x + 2, hy + 3), word_txt, font=chosen_font, fill=(0, 0, 0, 218))
            draw.text((cursor_x, hy), word_txt, font=chosen_font, fill=color)
            wb = draw.textbbox((0, 0), word_txt, font=chosen_font)
            cursor_x += (wb[2] - wb[0]) + (space_w if idx_w < len(row) - 1 else 0)
        hy += line_h

    # Assinatura minimalista sob a manchete (barra esmeralda 96x6px)
    draw.rounded_rectangle([SAFE_LEFT, hy + 8, SAFE_LEFT + 96, hy + 14], radius=3, fill=(*COLOR_EMERALD, 235))

    # 3. Handle limpo '@umfuturoproximonews' posicionado logo acima do modal/card de destaque
    wm_y = (CARD_Y1 - 40) if mode_hint == 'animated_reel' else (CARD_Y1 - 40)
    _draw_subtle_channel_watermark(draw, SAFE_LEFT, wm_y, social_handle=social_handle)

    # 4. Trilho de fundo sutil da barra de progresso na Safe Zone (y=1412, x=68..896)
    draw.rounded_rectangle([CARD_X1, PROGRESS_Y, CARD_X2, PROGRESS_Y + 5], radius=2, fill=(255, 255, 255, 42))

    composed = Image.alpha_composite(scrim, fg)
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    composed.save(dest_png, format='PNG')
    return dest_png


def render_progressive_highlight_cards(
    bullets: List[str],
    out_dir: Path,
    slug: str,
    portal_domain: str = 'umfuturoproximo.com.br',
    social_handle: str = '@umfuturoproximonews',
    cta_keyword: str = '',
    cta_question: str = '',
) -> Tuple[List[Path], Path]:
    """
    Gera 3 cards individuais estilo Glassmorphism (1080x1920 RGBA, posicionados em x=68..896, y=1014..1198)
    para revelação progressiva (1 destaque por vez: 01/03 -> 02/03 -> 03/03) + 1 Toast CTA final (últimos 2,5s).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    clean_bullets = [b.strip() for b in (bullets or []) if b and b.strip()][:3]
    total = max(1, len(clean_bullets))
    card_paths: List[Path] = []

    font_step = _load_font(black=True, size=18)
    font_body = _load_font(bold=True, size=29)

    for idx, b_txt in enumerate(clean_bullets, start=1):
        img = Image.new('RGBA', (VIDEO_W, VIDEO_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        lines = _wrap_text(d, b_txt, font_body, (CARD_X2 - CARD_X1) - 56)[:3]
        box_h = 184 if len(lines) <= 2 else 212
        # Mantém o topo fixo em CARD_Y1 para nunca colidir com '@umfuturoproximonews' logo acima
        y1 = CARD_Y1
        y2 = CARD_Y1 + box_h

        # Sombra externa suave + corpo glass escuro translúcido
        d.rounded_rectangle([CARD_X1 + 2, y1 + 4, CARD_X2 + 2, y2 + 4], radius=22, fill=(0, 0, 0, 110))
        d.rounded_rectangle(
            [CARD_X1, y1, CARD_X2, y2],
            radius=22,
            fill=(12, 19, 17, 206),
            outline=(0, 214, 108, 155),
            width=2,
        )

        d.text((CARD_X1 + 28, y1 + 20), f"DESTAQUE 0{idx} / 0{total}", font=font_step, fill=(*COLOR_EMERALD, 255))

        # Indicadores visuais de etapa no canto direito do card ([━━ · ·])
        dot_cursor = CARD_X2 - 96
        for step_i in range(1, total + 1):
            is_curr = step_i == idx
            is_past = step_i < idx
            w_pill = 22 if is_curr else 10
            col_pill = (
                (*COLOR_EMERALD, 255)
                if is_curr
                else ((*COLOR_EMERALD, 115) if is_past else (255, 255, 255, 68))
            )
            d.rounded_rectangle([dot_cursor, y1 + 26, dot_cursor + w_pill, y1 + 35], radius=4, fill=col_pill)
            dot_cursor += w_pill + 10

        ty = y1 + 60
        for line_idx, line in enumerate(lines):
            col_line = (*COLOR_WHITE, 255) if line_idx == 0 else (222, 230, 226, 255)
            d.text((CARD_X1 + 28, ty), line, font=font_body, fill=col_line)
            ty += 39

        c_path = out_dir / f"{slug}_card_{idx}.png"
        img.save(c_path, format='PNG')
        card_paths.append(c_path)

    # Toast CTA elegante para os últimos ~2,5s (substitui o rodapé fixo!)
    cta_img = Image.new('RGBA', (VIDEO_W, VIDEO_H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cta_img)
    cy1, cy2 = CARD_Y1, CARD_Y2
    cd.rounded_rectangle([CARD_X1 + 2, cy1 + 4, CARD_X2 + 2, cy2 + 4], radius=22, fill=(0, 0, 0, 125))
    cd.rounded_rectangle(
        [CARD_X1, cy1, CARD_X2, cy2],
        radius=22,
        fill=(10, 22, 17, 224),
        outline=(0, 214, 108, 238),
        width=2,
    )
    font_cta_k = _load_font(black=True, size=18)
    font_cta_m = _load_font(black=True, size=34)
    font_cta_s = _load_font(bold=True, size=21)

    kw_clean = re.sub(r'[^A-Za-zÀ-ÿ0-9]', '', (cta_keyword or '').strip()).upper()
    if kw_clean:
        cd.text((CARD_X1 + 28, cy1 + 18), "PARTICIPE NOS COMENTÁRIOS", font=font_cta_k, fill=(*COLOR_EMERALD, 255))
        cd.text((CARD_X1 + 28, cy1 + 54), f'COMENTA "{kw_clean}"', font=font_cta_m, fill=(*COLOR_WHITE, 255))
        sub_txt = (cta_question or f"Deixe {kw_clean} nos comentários!").strip()
        sub_lines = _wrap_text(cd, sub_txt, font_cta_s, (CARD_X2 - CARD_X1) - 56)[:2]
        sy = cy1 + 108
        for sline in sub_lines:
            cd.text((CARD_X1 + 28, sy), sline, font=font_cta_s, fill=(198, 212, 206, 255))
            sy += 27
    else:
        cd.text((CARD_X1 + 28, cy1 + 20), "LEIA A ANÁLISE COMPLETA", font=font_cta_k, fill=(*COLOR_EMERALD, 255))
        cd.text((CARD_X1 + 28, cy1 + 58), portal_domain, font=font_cta_m, fill=(*COLOR_WHITE, 255))
        handle_clean = social_handle if social_handle.startswith('@') else f"@{social_handle}"
        cd.text(
            (CARD_X1 + 28, cy1 + 114),
            f"Link direto na bio {handle_clean}  →",
            font=font_cta_s,
            fill=(198, 212, 206, 255),
        )

    cta_path = out_dir / f"{slug}_cta_toast.png"
    cta_img.save(cta_path, format='PNG')
    return card_paths, cta_path


def render_highlights_overlay_card(
    bullets: List[str],
    dest_png: Path,
) -> Path:
    """Wrapper de compatibilidade: gera o primeiro card glass progressivo em dest_png."""
    cards, _ = render_progressive_highlight_cards(
        bullets=bullets,
        out_dir=dest_png.parent,
        slug=dest_png.stem.replace('_highlights', ''),
    )
    if cards:
        shutil.copyfile(cards[0], dest_png)
    return dest_png


def render_reel_cover(
    cover_image_path: Path,
    frame_overlay_png: Path,
    dest_jpg: Path,
) -> Path:
    """
    Gera a capa Full-Bleed 1080x1920 do Reel.
    Como toda a tipografia do overlay vive em y=294..1418, o corte central 4:5 (285..1635)
    do Feed e da grade do perfil do Instagram preserva 100% da manchete sem cortes!
    """
    photo = Image.open(cover_image_path).convert('RGB')
    fitted = ImageOps.fit(photo, (VIDEO_W, VIDEO_H), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45)).convert('RGBA')
    overlay = Image.open(frame_overlay_png).convert('RGBA')
    composed = Image.alpha_composite(fitted, overlay).convert('RGB')
    dest_jpg.parent.mkdir(parents=True, exist_ok=True)
    composed.save(dest_jpg, format='JPEG', quality=93)
    return dest_jpg


def render_youtube_shorts_cover(
    cover_image_path: Path,
    headline: str,
    category_name: str,
    dest_jpg: Path,
    headline_marked: str = '',
    social_handle: str = '@umfuturoproximonews',
) -> Path:
    """
    Gera miniatura (capa) de alta leitura em série para YouTube Shorts (1080x1920, JPG <= 2MB):
    - Identidade de série reconhecível na aba Shorts, Busca e Sugeridos:
      moldura esmeralda sutil + pill da editoria + 2 a 3 linhas GIGANTES de alto contraste (74–88px)
      com destaque verde-esmeralda na palavra-chave.
    """
    photo = Image.open(cover_image_path).convert('RGB')
    base = ImageOps.fit(photo, (VIDEO_W, VIDEO_H), method=Image.Resampling.LANCZOS, centering=(0.5, 0.42)).convert('RGBA')

    # Gradiente forte no topo/centro-alto e base para leitura instantânea mesmo em miniatura pequena
    grad = Image.new('RGBA', (VIDEO_W, VIDEO_H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(VIDEO_H):
        if y < 220:
            a = int(195 - (y / 220) * 35)
        elif y < 1020:
            t = (y - 220) / 800
            a = int(160 + 55 * math.sin(t * math.pi))
        elif y < 1480:
            t = (y - 1020) / 460
            a = int(160 - 70 * t)
        else:
            t = (y - 1480) / 440
            a = int(90 + 135 * t)
        gd.line([(0, y), (VIDEO_W, y)], fill=(8, 12, 10, min(238, max(70, a))))

    composed = Image.alpha_composite(base, grad)
    draw = ImageDraw.Draw(composed)

    # Faixa superior de série (identidade visual instantânea no grid do canal)
    draw.rectangle([0, 0, VIDEO_W, 18], fill=(*COLOR_EMERALD, 255))

    # Pill da editoria centralizado
    cat_label = (category_name or 'TECNOLOGIA').upper()
    font_cat = _load_font(black=True, size=28)
    cbox = draw.textbbox((0, 0), cat_label, font=font_cat)
    tw, th = cbox[2] - cbox[0], cbox[3] - cbox[1]
    cw, ch = tw + 64, 62
    cx, cy = (VIDEO_W - cw) // 2, 290
    draw.rounded_rectangle(
        [cx, cy, cx + cw, cy + ch],
        radius=31,
        fill=(*COLOR_EMERALD, 255),
    )
    draw.text(
        (cx + (cw - tw) // 2 - cbox[0], cy + (ch - th) // 2 - cbox[1]),
        cat_label,
        font=font_cat,
        fill=(*COLOR_BG_DARK, 255),
    )

    # Texto gigante em 2-3 linhas centralizado para leitura na busca/aba Shorts
    short_title = re.sub(r'#\S+', '', headline or '').strip()
    styled_tokens = _parse_highlighted_words(short_title, headline_marked=headline_marked)
    max_text_w = VIDEO_W - 128

    chosen_font = _load_font(black=True, size=84)
    styled_lines: List[List[Tuple[str, bool]]] = []
    for fsize in (88, 80, 72, 64, 56):
        f_try = _load_font(black=True, size=fsize)
        wrapped = _wrap_styled_words(draw, styled_tokens, f_try, max_text_w)
        if len(wrapped) <= 3:
            chosen_font = f_try
            styled_lines = wrapped
            break
    if not styled_lines:
        chosen_font = _load_font(black=True, size=56)
        styled_lines = _wrap_styled_words(draw, styled_tokens, chosen_font, max_text_w)[:4]

    line_h = int(chosen_font.size * 1.18)
    total_h = len(styled_lines) * line_h
    start_y = 430 + max(0, (440 - total_h) // 2)
    space_w = draw.textbbox((0, 0), " ", font=chosen_font)[2]

    hy = start_y
    for row in styled_lines:
        # Calcula largura total da linha para centralizar
        row_w = 0
        widths = []
        for idx_w, (w_txt, _) in enumerate(row):
            wb = draw.textbbox((0, 0), w_txt, font=chosen_font)
            ww = wb[2] - wb[0]
            widths.append(ww)
            row_w += ww + (space_w if idx_w < len(row) - 1 else 0)
        cursor_x = (VIDEO_W - row_w) // 2
        for idx_w, (w_txt, is_hi) in enumerate(row):
            col = (*COLOR_EMERALD, 255) if is_hi else (*COLOR_WHITE, 255)
            draw.text(
                (cursor_x, hy),
                w_txt,
                font=chosen_font,
                fill=col,
                stroke_width=8,
                stroke_fill=(0, 0, 0, 245),
            )
            cursor_x += widths[idx_w] + space_w
        hy += line_h

    # Assinatura limpa na base
    brand_font = _load_font(black=True, size=34)
    brand_txt = "UM FUTURO.PRÓXIMO"
    bb = draw.textbbox((0, 0), brand_txt, font=brand_font)
    bw = bb[2] - bb[0]
    draw.text(
        ((VIDEO_W - bw) // 2, 1650),
        brand_txt,
        font=brand_font,
        fill=(*COLOR_WHITE, 235),
        stroke_width=4,
        stroke_fill=(0, 0, 0, 220),
    )
    draw.rounded_rectangle([(VIDEO_W - 140) // 2, 1706, (VIDEO_W + 140) // 2, 1714], radius=4, fill=(*COLOR_EMERALD, 245))

    dest_jpg.parent.mkdir(parents=True, exist_ok=True)
    composed.convert('RGB').save(dest_jpg, format='JPEG', quality=90, optimize=True)
    return dest_jpg


def render_carousel_slides(
    cover_image_path: Path,
    script_pkg: Dict[str, Any],
    out_dir: Path,
    portal_domain: str = 'umfuturoproximo.com.br',
    social_handle: str = '@umfuturoproximonews',
) -> List[Path]:
    """
    Gera um carrossel editorial 4:5 (1080x1350) de 3 slides para Feed do Instagram / Photo Mode.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    W, H = 1080, 1350
    pad_x = 64
    cat_label = (script_pkg.get('category_name') or 'TECNOLOGIA').upper()
    headline = script_pkg.get('hook_headline') or script_pkg.get('title', '')
    bullets = script_pkg.get('bullets') or []
    slides: List[Path] = []

    # --- SLIDE 1: CAPA ---
    s1 = Image.open(cover_image_path).convert('RGB')
    s1 = ImageOps.fit(s1, (W, H), method=Image.Resampling.LANCZOS).convert('RGBA')
    grad = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    for y in range(H):
        if y < 220:
            alpha = int(210 * (1 - y / 220))
        elif y > 520:
            t = (y - 520) / (H - 520)
            alpha = int(40 + 212 * (t ** 1.15))
        else:
            alpha = 30
        gdraw.line([(0, y), (W, y)], fill=(10, 10, 10, min(252, alpha)))

    s1 = Image.alpha_composite(s1, grad)
    d1 = ImageDraw.Draw(s1)
    d1.rectangle([0, 0, W, 10], fill=(*COLOR_EMERALD, 255))
    _draw_brand_logo(d1, pad_x, 48, handle=social_handle)

    font_cat = _load_font(black=True, size=22)
    cw = d1.textbbox((0, 0), cat_label, font=font_cat)[2] + 34
    cy = 760
    d1.rounded_rectangle([pad_x, cy, pad_x + cw, cy + 42], radius=8, fill=(*COLOR_EMERALD, 255))
    d1.text((pad_x + 17, cy + 7), cat_label, font=font_cat, fill=COLOR_BG_DARK)

    font_h1 = _load_font(black=True, size=54)
    h_lines = _wrap_text(d1, headline, font_h1, W - pad_x * 2)
    if len(h_lines) > 4:
        font_h1 = _load_font(black=True, size=44)
        h_lines = _wrap_text(d1, headline, font_h1, W - pad_x * 2)[:5]

    hy = 824
    for line in h_lines:
        d1.text((pad_x, hy), line, font=font_h1, fill=COLOR_WHITE)
        hy += int(font_h1.size * 1.2)

    font_swipe = _load_font(bold=True, size=24)
    d1.text((pad_x, H - 82), "Deslize para os 3 destaques da matéria  →", font=font_swipe, fill=COLOR_EMERALD)

    p1 = out_dir / f"{script_pkg['slug']}_slide1.jpg"
    s1.convert('RGB').save(p1, format='JPEG', quality=93)
    slides.append(p1)

    # --- SLIDE 2: 3 PONTOS-CHAVE ---
    s2 = Image.new('RGB', (W, H), COLOR_BG_DARK)
    d2 = ImageDraw.Draw(s2)
    d2.rectangle([0, 0, W, 10], fill=COLOR_EMERALD)
    _draw_brand_logo(d2, pad_x, 48, handle=social_handle)

    font_s2_title = _load_font(black=True, size=42)
    d2.text((pad_x, 150), "O QUE VOCÊ PRECISA SABER", font=font_s2_title, fill=COLOR_WHITE)
    d2.rectangle([pad_x, 212, pad_x + 140, 218], fill=COLOR_EMERALD)

    font_b = _load_font(bold=True, size=32)
    font_n = _load_font(black=True, size=30)
    by = 265
    for idx, b in enumerate(bullets[:3], start=1):
        blines = _wrap_text(d2, b, font_b, W - pad_x * 2 - 110)[:4]
        bh = max(180, len(blines) * 44 + 64)
        d2.rounded_rectangle([pad_x, by, W - pad_x, by + bh], radius=22, fill=COLOR_CARD_DARK, outline=COLOR_EMERALD_DARK, width=2)
        d2.rounded_rectangle([pad_x + 28, by + 32, pad_x + 80, by + 84], radius=14, fill=COLOR_EMERALD)
        d2.text((pad_x + 45, by + 38), str(idx), font=font_n, fill=COLOR_BG_DARK)
        ty = by + 30
        for bl in blines:
            d2.text((pad_x + 106, ty), bl, font=font_b, fill=COLOR_SOFT_GRAY)
            ty += 44
        by += bh + 34

    d2.text((pad_x, H - 82), f"Análise completa em {portal_domain}  →", font=font_swipe, fill=COLOR_EMERALD)
    p2 = out_dir / f"{script_pkg['slug']}_slide2.jpg"
    s2.save(p2, format='JPEG', quality=93)
    slides.append(p2)

    # --- SLIDE 3: CTA PORTAL ---
    s3 = Image.new('RGB', (W, H), COLOR_BG_DARK)
    d3 = ImageDraw.Draw(s3)
    d3.rectangle([0, 0, W, 10], fill=COLOR_EMERALD)
    _draw_brand_logo(d3, pad_x, 48, handle=social_handle)

    d3.rounded_rectangle([pad_x, 270, W - pad_x, 1060], radius=30, fill=COLOR_CARD_DARK, outline=COLOR_EMERALD, width=3)
    font_s3_kicker = _load_font(black=True, size=26)
    font_s3_big = _load_font(black=True, size=52)
    font_s3_sub = _load_font(bold=True, size=30)

    d3.text((pad_x + 56, 340), "LEIA A REPORTAGEM COMPLETA", font=font_s3_kicker, fill=COLOR_EMERALD)
    cta_lines = _wrap_text(d3, "Aprofunde-se nos dados técnicos, contexto de mercado e impactos reais no Brasil.", font_s3_big, W - (pad_x + 56) * 2)
    cy3 = 405
    for line in cta_lines:
        d3.text((pad_x + 56, cy3), line, font=font_s3_big, fill=COLOR_WHITE)
        cy3 += 64

    d3.rounded_rectangle([pad_x + 56, 755, W - pad_x - 56, 875], radius=18, fill=COLOR_EMERALD)
    font_btn = _load_font(black=True, size=34)
    btn_txt = f"🌐 {portal_domain}"
    bw = d3.textbbox((0, 0), btn_txt, font=font_btn)[2]
    d3.text(((W - bw) // 2, 792), btn_txt, font=font_btn, fill=COLOR_BG_DARK)

    d3.text((pad_x + 56, 920), f"🔗 Link direto clicável na bio {social_handle}", font=font_s3_sub, fill=COLOR_WHITE)
    d3.text((pad_x + 56, 972), "✍️ Por Riccardo Malfer • Editor & Especialista em IA", font=_load_font(bold=False, size=24), fill=COLOR_MUTED)

    p3 = out_dir / f"{script_pkg['slug']}_slide3.jpg"
    s3.save(p3, format='JPEG', quality=93)
    slides.append(p3)

    return slides


def _synthesize_proportional_words(text: str, total_duration: float) -> List[Dict[str, Any]]:
    words = [w for w in (text or '').split() if w.strip()]
    if not words:
        return []
    usable = max(1.0, total_duration - 0.15)
    total_weight = max(1, sum(len(w) + (2 if w.endswith(('.', ',', '!', '?', ';', ':')) else 0) for w in words))
    cursor = 0.04
    events: List[Dict[str, Any]] = []
    for w in words:
        weight = len(w) + (2 if w.endswith(('.', ',', '!', '?', ';', ':')) else 0)
        dur = usable * (weight / total_weight)
        events.append({'start': cursor, 'end': cursor + dur, 'text': w})
        cursor += dur
    return events


def _format_srt_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _format_ass_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_word(word: str) -> str:
    return (word or '').replace('\\', '').replace('{', '(').replace('}', ')')


def _group_words_into_phrases(
    words: List[Dict[str, Any]],
    max_words_per_cue: int = 4,
    max_chars_per_cue: int = 26,
) -> List[List[Dict[str, Any]]]:
    groups: List[List[Dict[str, Any]]] = []
    curr: List[Dict[str, Any]] = []
    curr_chars = 0

    for w in words:
        w_txt = (w.get('text') or '').strip()
        if not w_txt:
            continue
        if curr and (
            len(curr) >= max_words_per_cue
            or (curr_chars + 1 + len(w_txt)) > max_chars_per_cue
            or curr[-1]['text'].endswith(('.', '!', '?', ':', ';'))
        ):
            groups.append(curr)
            curr = []
            curr_chars = 0
        curr.append({'start': float(w['start']), 'end': float(w['end']), 'text': w_txt})
        curr_chars += len(w_txt) + (1 if curr_chars else 0)

    if curr:
        groups.append(curr)
    return groups


def _build_punchy_srt_from_words(
    words: List[Dict[str, Any]],
    max_words_per_cue: int = 4,
    max_chars_per_cue: int = 28,
) -> str:
    groups = _group_words_into_phrases(words, max_words_per_cue=max_words_per_cue, max_chars_per_cue=max_chars_per_cue)
    cues = [(g[0]['start'], g[-1]['end'], " ".join(x['text'] for x in g)) for g in groups]

    blocks = []
    for idx, (st, en, txt) in enumerate(cues, start=1):
        en_safe = max(st + 0.30, en)
        if idx < len(cues) and cues[idx][0] > st + 0.15:
            en_safe = min(en_safe, cues[idx][0] - 0.02)
        blocks.append(f"{idx}\n{_format_srt_ts(st)} --> {_format_srt_ts(en_safe)}\n{txt}\n")
    return "\n".join(blocks)


def _split_ass_tokens_two_lines(rendered_tokens: List[str], plain_words: List[str], max_chars_line: int = 23) -> str:
    """
    Força quebra limpa em até 2 linhas curtas balanceadas (usando \\N no ASS)
    para que \\pos() nunca estoure a largura e invada os ícones laterais do TikTok/Reels.
    """
    full_plain = " ".join(plain_words)
    if len(full_plain) <= max_chars_line or len(rendered_tokens) <= 2:
        return " ".join(rendered_tokens)

    # Escolhe o ponto de corte que deixa as 2 linhas mais equilibradas e dentro da largura segura
    best_split = len(rendered_tokens) // 2
    best_diff = 10_000
    for i in range(1, len(rendered_tokens)):
        l1 = len(" ".join(plain_words[:i]))
        l2 = len(" ".join(plain_words[i:]))
        penalty = max(0, l1 - max_chars_line) * 4 + max(0, l2 - max_chars_line) * 4
        score = abs(l1 - l2) + penalty
        if score < best_diff:
            best_diff = score
            best_split = i

    return " ".join(rendered_tokens[:best_split]) + r"\N" + " ".join(rendered_tokens[best_split:])


def _build_karaoke_ass_from_words(words: List[Dict[str, Any]]) -> str:
    """
    Gera arquivo SubStation Alpha (.ass) nativo em 1080x1920 para o FFmpeg:
    - Largura reduzida em até 2 linhas curtas (máx ~23 chars/linha) centralizadas em x=456, y=1338,
      deixando ~236px livres na direita para os ícones de curtir/comentar/salvar/compartilhar do TikTok e Reels.
    - Cada palavra falada brilha em Verde-Esmeralda (#00D66C -> BGR &H006CD600&) sem piscar entre palavras.
    """
    font_name = "Segoe UI Black" if (Path(r"C:\Windows\Fonts\seguibl.ttf").exists()) else "Arial"
    margin_r = VIDEO_W - SUBTITLE_SAFE_RIGHT
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {VIDEO_W}\n"
        f"PlayResY: {VIDEO_H}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Editorial,{font_name},40,&H00FFFFFF,&H006CD600,&H00070908,&H96000000,"
        f"-1,0,0,0,100,100,0,0,1,3.8,1.8,5,{SAFE_LEFT},{margin_r},120,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    groups = _group_words_into_phrases(words, max_words_per_cue=6, max_chars_per_cue=42)
    events_lines: List[str] = []

    for g_idx, group in enumerate(groups):
        next_group_start = groups[g_idx + 1][0]['start'] if (g_idx + 1) < len(groups) else None
        plain_words = [_escape_ass_word(kw['text']) for kw in group]
        for w_idx, w in enumerate(group):
            st = max(0.0, w['start'])
            if w_idx + 1 < len(group):
                # Contíguo até o início da próxima palavra da mesma frase para zero flicker!
                en = max(st + 0.08, group[w_idx + 1]['start'])
            else:
                en = max(st + 0.24, w['end'])
                if next_group_start is not None and next_group_start > st + 0.12:
                    en = min(en + 0.08, next_group_start - 0.01)

            rendered_tokens = []
            for k_idx, safe_w in enumerate(plain_words):
                if k_idx == w_idx:
                    rendered_tokens.append(r"{\c&H006CD600&\fscx103\fscy103}" + safe_w + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                else:
                    rendered_tokens.append(safe_w)

            wrapped_txt = _split_ass_tokens_two_lines(rendered_tokens, plain_words, max_chars_line=23)
            line_txt = f"{{\\an5\\pos({SUBTITLE_POS_X},{SUBTITLE_POS_Y})}}{wrapped_txt}"
            events_lines.append(
                f"Dialogue: 0,{_format_ass_ts(st)},{_format_ass_ts(en)},Editorial,,0,0,0,,{line_txt}"
            )

    return header + "\n".join(events_lines) + "\n"


def _build_fallback_srt(text: str, total_duration: float) -> str:
    words = _synthesize_proportional_words(text, total_duration)
    return _build_punchy_srt_from_words(words)


def _write_srt_and_ass(words: List[Dict[str, Any]], srt_dest: Path) -> Path:
    srt_dest.parent.mkdir(parents=True, exist_ok=True)
    srt_dest.write_text(_build_punchy_srt_from_words(words), encoding='utf-8')
    ass_dest = srt_dest.with_suffix('.ass')
    ass_dest.write_text(_build_karaoke_ass_from_words(words), encoding='utf-8')
    return ass_dest


async def _synthesize_tts_and_srt_async(
    text: str,
    audio_dest: Path,
    srt_dest: Path,
    voice: str = 'pt-BR-AntonioNeural',
    rate: str = '+6%',
) -> bool:
    """
    Gera narração neural em pt-BR via edge-tts 7.x e grava legendas .srt + .ass karaoke.
    """
    import edge_tts

    clean_text = re.sub(r'\s+', ' ', (text or '').strip())
    if not clean_text:
        return False

    audio_dest.parent.mkdir(parents=True, exist_ok=True)
    word_events: List[Dict[str, Any]] = []
    sentence_events: List[Dict[str, Any]] = []

    try:
        communicate = edge_tts.Communicate(clean_text, voice=voice, rate=rate, boundary='WordBoundary')
    except TypeError:
        communicate = edge_tts.Communicate(clean_text, voice=voice, rate=rate)

    with open(audio_dest, 'wb') as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get('type')
            if ctype == 'audio':
                audio_file.write(chunk['data'])
            elif ctype == 'WordBoundary':
                offset_s = float(chunk.get('offset', 0)) / 10_000_000.0
                dur_s = float(chunk.get('duration', 0)) / 10_000_000.0
                word_txt = (chunk.get('text') or '').strip()
                if word_txt:
                    word_events.append({
                        'start': offset_s,
                        'end': offset_s + max(0.10, dur_s),
                        'text': word_txt,
                    })
            elif ctype == 'SentenceBoundary':
                offset_s = float(chunk.get('offset', 0)) / 10_000_000.0
                dur_s = max(0.4, float(chunk.get('duration', 0)) / 10_000_000.0)
                sent_txt = (chunk.get('text') or '').strip()
                if sent_txt:
                    sentence_events.append({'start': offset_s, 'end': offset_s + dur_s, 'text': sent_txt})

    if not word_events and sentence_events:
        for sev in sentence_events:
            s_words = sev['text'].split()
            if not s_words:
                continue
            total_chars = max(1, sum(len(w) for w in s_words))
            span = max(0.3, sev['end'] - sev['start'])
            cursor = sev['start']
            for w in s_words:
                w_dur = span * (len(w) / total_chars)
                word_events.append({'start': cursor, 'end': cursor + w_dur, 'text': w})
                cursor += w_dur

    if not word_events:
        dur = probe_video_info(audio_dest)['duration'] or 18.0
        word_events = _synthesize_proportional_words(clean_text, dur)

    _write_srt_and_ass(word_events, srt_dest)
    return True


def synthesize_tts_and_srt(
    text: str,
    audio_dest: Path,
    srt_dest: Path,
    voice: str = 'pt-BR-AntonioNeural',
    rate: str = '+6%',
) -> bool:
    try:
        ok = asyncio.run(_synthesize_tts_and_srt_async(text, audio_dest, srt_dest, voice=voice, rate=rate))
        if ok and audio_dest.exists() and audio_dest.stat().st_size > 1000:
            return True
    except Exception as e:
        logger.warning("Edge-TTS falhou (%s). Acionando fallback automático gTTS pt-BR...", e)

    try:
        from gtts import gTTS
        clean_text = re.sub(r'\s+', ' ', (text or '').strip())
        audio_dest.parent.mkdir(parents=True, exist_ok=True)
        raw_mp3 = audio_dest.with_suffix('.gtts_raw.mp3')
        gTTS(text=clean_text, lang='pt', tld='com.br', slow=False).save(str(raw_mp3))
        subprocess.run(
            ['ffmpeg', '-y', '-i', str(raw_mp3), '-filter:a', 'atempo=1.12', '-c:a', 'libmp3lame', '-q:a', '2', str(audio_dest)],
            capture_output=True,
            timeout=30,
        )
        if raw_mp3.exists():
            raw_mp3.unlink()
        dur = probe_video_info(audio_dest)['duration'] or 18.0
        _write_srt_and_ass(_synthesize_proportional_words(clean_text, dur), srt_dest)
        return audio_dest.exists() and audio_dest.stat().st_size > 1000
    except Exception as fallback_err:
        logger.error("Erro fatal nos motores TTS (Edge-TTS e gTTS): %s", fallback_err)
        return False


def synthesize_voice_and_srt(
    text: str,
    audio_dest: Path,
    srt_dest: Path,
    tts_provider: str = 'voicebox',
    voice: str = 'pt-BR-AntonioNeural',
    rate: str = '+6%',
    voicebox_dir: str = r'C:\Projetos\voice',
    voicebox_profile: str = 'Minha Voz',
    voicebox_model_size: str = '0.6B',
    voicebox_language: str = 'pt',
    voicebox_speed: float = 1.04,
) -> Dict[str, Any]:
    """
    Orquestrador unificado de narração + legendas (.srt + .ass karaoke):
    - tts_provider='voicebox': sintetiza na voz clonada (Qwen3-TTS GPU/headless)
      + acabamento acústico FFmpeg + timestamps palavra-a-palavra via faster-whisper.
    - Fallback seguro para Edge-TTS se necessário.
    """
    clean_text = re.sub(r'\s+', ' ', (text or '').strip())
    if (tts_provider or 'edge').lower() == 'voicebox':
        try:
            from .voicebox_cloner import (
                extract_word_timestamps_whisper,
                polish_voice_wav_to_mp3,
                synthesize_cloned_voice_wav,
            )

            raw_wav = audio_dest.with_suffix('.voicebox_raw.wav')
            vb_meta = synthesize_cloned_voice_wav(
                text=clean_text,
                output_wav=raw_wav,
                voicebox_dir=Path(voicebox_dir),
                profile=voicebox_profile,
                model_size=voicebox_model_size,
                language=voicebox_language,
            )
            polish_voice_wav_to_mp3(raw_wav, audio_dest, speed=voicebox_speed)
            if raw_wav.exists():
                try:
                    raw_wav.unlink()
                except Exception:
                    pass

            word_events = extract_word_timestamps_whisper(
                audio_dest,
                language=voicebox_language,
                reference_text=clean_text,
            )
            if not word_events:
                dur = probe_video_info(audio_dest)['duration'] or 18.0
                word_events = _synthesize_proportional_words(clean_text, dur)

            ass_dest = _write_srt_and_ass(word_events, srt_dest)
            return {
                'ok': True,
                'provider_used': 'voicebox',
                'voice_label': f"{voicebox_profile} (Qwen3-TTS {voicebox_model_size})",
                'ass_path': str(ass_dest),
                'meta': vb_meta,
            }
        except Exception as vb_err:
            logger.warning(
                "⚠️ Falha ao sintetizar com Voicebox (%s). Usando Edge-TTS como fallback automático.",
                vb_err,
            )

    ok = synthesize_tts_and_srt(
        text=clean_text,
        audio_dest=audio_dest,
        srt_dest=srt_dest,
        voice=voice,
        rate=rate,
    )
    return {
        'ok': ok,
        'provider_used': 'edge',
        'voice_label': voice,
        'ass_path': str(srt_dest.with_suffix('.ass')),
        'meta': {},
    }


def _escape_ffmpeg_subpath(path: Path) -> str:
    """Formata caminho Windows para o filtro subtitles='' do FFmpeg sem quebrar no 'C:'."""
    return str(path.resolve()).replace('\\', '/').replace(':', '\\:').replace("'", r"\'")


def _prepare_temp_subtitle_filter(subtitles_srt: Path, tag: str) -> Tuple[Path, str]:
    """
    Prefere o arquivo .ass Karaoke em 1080x1920 quando disponível;
    caso contrário aplica fallback estilizado sobre .srt na Safe Zone.
    """
    ass_candidate = subtitles_srt.with_suffix('.ass')
    if ass_candidate.exists() and ass_candidate.stat().st_size > 80:
        tmp_sub = Path(tempfile.gettempdir()) / f"ufp_{tag}_{os.getpid()}.ass"
        shutil.copyfile(ass_candidate, tmp_sub)
        escaped = _escape_ffmpeg_subpath(tmp_sub)
        return tmp_sub, f"subtitles='{escaped}'"

    tmp_sub = Path(tempfile.gettempdir()) / f"ufp_{tag}_{os.getpid()}.srt"
    shutil.copyfile(subtitles_srt, tmp_sub)
    escaped = _escape_ffmpeg_subpath(tmp_sub)
    sub_style = (
        "FontName=Segoe UI Black,FontSize=13,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00080A09,BackColour=&H80000000,BorderStyle=1,"
        "Outline=2,Shadow=1,Bold=1,Alignment=2,MarginL=24,MarginR=58,MarginV=84"
    )
    return tmp_sub, f"subtitles='{escaped}':force_style='{sub_style}'"


def render_vertical_video_from_clip(
    source_video: Path,
    frame_overlay_png: Path,
    narration_mp3: Path,
    subtitles_srt: Path,
    output_mp4: Path,
    duck_original_audio: float = 0.0,
    cta_toast_png: Optional[Path] = None,
) -> Path:
    """
    Compõe o vídeo 9:16 (1080x1920) para os modos 'video_clip' e 'google_flow':
    - Se o vídeo-fonte já for vertical (9:16), preenche 100% Full-Bleed!
    - Se for horizontal (16:9), preenche o canvas 1080x1920 inteiro com Atmospheric Motion Blur
      escuro (zero barras pretas mortas e zero linhas verdes duras!) + quadro nítido centralizado.
    - Por padrão muta o áudio original de terceiros (duck_original_audio=0.0) para evitar
      silenciamento por música com copyright no TikTok e Instagram.
    - Exibe Toast CTA apenas nos últimos 2,5s + legendas Karaoke .ass na Safe Zone.
    """
    audio_info = probe_video_info(narration_mp3)
    vid_info = probe_video_info(source_video)
    target_dur = max(6.0, audio_info['duration'] + 0.5)
    cta_start = round(max(2.5, target_dur - 2.6), 2)
    bar_w = CARD_X2 - CARD_X1

    tmp_sub, sub_filter = _prepare_temp_subtitle_filter(subtitles_srt, tag='clip')

    src_w = max(1, int(vid_info.get('width') or 1920))
    src_h = max(1, int(vid_info.get('height') or 1080))
    is_vertical_source = (src_w / src_h) <= 0.82

    cmd = ['ffmpeg', '-y']
    if 0 < vid_info['duration'] < target_dur:
        cmd.extend(['-stream_loop', '-1', '-t', f"{target_dur + 0.8:.2f}"])
    cmd.extend(['-i', str(source_video)])
    cmd.extend(['-i', str(frame_overlay_png)])

    has_cta = bool(cta_toast_png and Path(cta_toast_png).exists())
    if has_cta:
        cmd.extend(['-loop', '1', '-framerate', '30', '-t', f"{target_dur:.2f}", '-i', str(cta_toast_png)])
    cmd.extend(['-i', str(narration_mp3)])
    audio_idx = 3 if has_cta else 2

    vf_complex: List[str] = []
    if is_vertical_source:
        vf_complex.append(
            f"[0:v]scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
            f"crop={VIDEO_W}:{VIDEO_H},setsar=1[vstaged]"
        )
    else:
        # Fundo Atmospheric Motion Blur ultra-rápido (downscale -> blur -> upscale) + split seguro sem deadlock
        fg_max_h = 620
        vf_complex.extend([
            "[0:v]split=2[vsrc_bg][vsrc_fg]",
            f"[vsrc_bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
            f"boxblur=12:3,eq=brightness=-0.30:saturation=1.12,scale={VIDEO_W}:{VIDEO_H},setsar=1[vbg]",
            f"[vsrc_fg]scale={VIDEO_W}:{fg_max_h}:force_original_aspect_ratio=decrease,setsar=1[vfg]",
            "[vbg][vfg]overlay=(W-w)/2:575[vstaged]",
        ])

    vf_complex.append("[vstaged][1:v]overlay=0:0[vframed]")
    curr_v = "[vframed]"

    if has_cta:
        vf_complex.extend([
            f"[2:v]format=rgba,fade=t=in:st={cta_start}:d=0.32:alpha=1[vcta]",
            f"{curr_v}[vcta]overlay=0:0:enable='between(t,{cta_start},{target_dur:.2f})'[vwithcta]",
        ])
        curr_v = "[vwithcta]"

    vf_complex.append(
        f"{curr_v}drawbox=x={CARD_X1}:y={PROGRESS_Y}:w='{bar_w}*min(1,t/{target_dur:.2f})':h=5:color=#00D66C@0.95:t=fill,"
        f"{sub_filter}[vout]"
    )

    if vid_info.get('has_audio') and duck_original_audio > 0.01:
        vf_complex.append(f"[0:a]volume={duck_original_audio:.2f}[aorig]")
        vf_complex.append(f"[{audio_idx}:a]volume=1.05[avoice]")
        vf_complex.append("[avoice][aorig]amix=inputs=2:duration=first:dropout_transition=2[aout]")
        audio_map = '[aout]'
    else:
        audio_map = f'{audio_idx}:a'

    cmd.extend([
        '-filter_complex', ';'.join(vf_complex),
        '-map', '[vout]',
        '-map', audio_map,
        '-t', f"{target_dur:.2f}",
        '-r', '30',
        '-c:v', 'libx264',
        '-preset', 'medium',
        '-crf', '20',
        '-pix_fmt', 'yuv420p',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-movflags', '+faststart',
        str(output_mp4),
    ])

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg falhou (code {res.returncode}): {res.stderr[-700:]}")
    finally:
        if tmp_sub.exists():
            try:
                tmp_sub.unlink()
            except Exception:
                pass

    logger.info("🎬 Vídeo 9:16 Full-Bleed (clipe) renderizado: %s (%.1fs)", output_mp4, target_dur)
    return output_mp4


def render_animated_news_reel(
    cover_image_path: Path,
    frame_overlay_png: Path,
    highlights_overlay_png: Optional[Path],
    narration_mp3: Path,
    subtitles_srt: Path,
    output_mp4: Path,
    progressive_card_pngs: Optional[List[Path]] = None,
    cta_toast_png: Optional[Path] = None,
) -> Path:
    """
    Compõe o vídeo 9:16 Full-Bleed (1080x1920) para o modo 'animated_reel':
    - Movimento cinematográfico Ken Burns 100% tela cheia (1080x1920, 30fps, zero barras pretas).
    - Coreografia temporal de agência:
        * 0% .. 20%: Gancho visual limpo (apenas imagem viva + manchete com destaque esmeralda + legenda Karaoke).
        * 20% .. 87%: Revelação progressiva (1 card glass por vez: 01/03 -> 02/03 -> 03/03) com fade suave.
        * Últimos ~2,5s (87% .. 100%): Toast CTA elegante dentro da Safe Zone.
    """
    audio_info = probe_video_info(narration_mp3)
    target_dur = max(10.0, audio_info['duration'] + 0.55)
    total_frames = int(math.ceil(target_dur * 30)) + 15
    bar_w = CARD_X2 - CARD_X1

    # Imagem base oversampled 9:16 (1350x2400) para zoompan Full-Bleed sem serrilhado
    work_dir = output_mp4.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    hi_cover = work_dir / '_kenburns_fullbleed.jpg'
    src_im = Image.open(cover_image_path).convert('RGB')
    src_im = ImageOps.fit(src_im, (1350, 2400), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
    src_im.save(hi_cover, format='JPEG', quality=95)

    tmp_sub, sub_filter = _prepare_temp_subtitle_filter(subtitles_srt, tag='anim')

    cards: List[Path] = [Path(p) for p in (progressive_card_pngs or []) if Path(p).exists()]
    if not cards and highlights_overlay_png and Path(highlights_overlay_png).exists():
        cards = [Path(highlights_overlay_png)]

    has_cta = bool(cta_toast_png and Path(cta_toast_png).exists())

    # Janelas temporais progressivas sem sobreposição
    cta_dur = 2.5 if target_dur >= 13.0 else 2.0
    cta_start = round(max(target_dur * 0.84, target_dur - cta_dur), 2)
    cards_window_start = round(min(3.8, target_dur * 0.20), 2)
    cards_window_end = round(max(cards_window_start + 3.0, cta_start - 0.12), 2)

    cmd = [
        'ffmpeg', '-y',
        '-i', str(hi_cover),                                                  # [0:v] zoompan expande 1 frame -> total_frames
        '-i', str(frame_overlay_png),                                         # [1:v] eof_action=repeat
    ]

    next_idx = 2
    card_specs: List[Tuple[int, float, float]] = []
    if cards:
        slot_dur = (cards_window_end - cards_window_start) / len(cards)
        for i, cpath in enumerate(cards):
            st = round(cards_window_start + i * slot_dur, 2)
            en = round(cards_window_start + (i + 1) * slot_dur - 0.06, 2)
            cmd.extend(['-loop', '1', '-framerate', '30', '-t', f"{target_dur:.2f}", '-i', str(cpath)])
            card_specs.append((next_idx, st, en))
            next_idx += 1

    cta_idx: Optional[int] = None
    if has_cta:
        cmd.extend(['-loop', '1', '-framerate', '30', '-t', f"{target_dur:.2f}", '-i', str(cta_toast_png)])
        cta_idx = next_idx
        next_idx += 1

    cmd.extend(['-i', str(narration_mp3)])
    audio_idx = next_idx

    vf_complex: List[str] = [
        # Ken Burns Full-Bleed 1080x1920 com micro punch-in dinâmico nos primeiros 0.5s (Frame 0 vivo)
        f"[0:v]zoompan=z='if(lt(on,15),1.0+0.005*on,min(1.075+(on-15)*0.00032,1.18))':"
        f"x='iw/2-(iw/zoom/2)+((iw-iw/zoom)*0.20*sin(on/90))':"
        f"y='ih/2-(ih/zoom/2)+((ih-ih/zoom)*0.10*cos(on/110))':"
        f"d={total_frames}:s={VIDEO_W}x{VIDEO_H}:fps=30,setsar=1[vkb]",
        # Aplica Scrim Cinematográfico + Pill Editoria + Manchete Esmeralda + Marca d'água sutil
        "[vkb][1:v]overlay=0:0[vframed]",
    ]
    curr_v = "[vframed]"

    for inp_idx, st, en in card_specs:
        fade_out_st = round(max(st + 0.40, en - 0.28), 2)
        v_card_lbl = f"[vcard{inp_idx}]"
        v_out_lbl = f"[vstep{inp_idx}]"
        vf_complex.extend([
            f"[{inp_idx}:v]format=rgba,fade=t=in:st={st}:d=0.32:alpha=1,"
            f"fade=t=out:st={fade_out_st}:d=0.26:alpha=1{v_card_lbl}",
            f"{curr_v}{v_card_lbl}overlay=0:0:enable='between(t,{st},{en})'{v_out_lbl}",
        ])
        curr_v = v_out_lbl

    if cta_idx is not None:
        vf_complex.extend([
            f"[{cta_idx}:v]format=rgba,fade=t=in:st={cta_start}:d=0.32:alpha=1[vcta]",
            f"{curr_v}[vcta]overlay=0:0:enable='between(t,{cta_start},{target_dur:.2f})'[vwithcta]",
        ])
        curr_v = "[vwithcta]"

    vf_complex.append(
        f"{curr_v}drawbox=x={CARD_X1}:y={PROGRESS_Y}:w='{bar_w}*min(1,t/{target_dur:.2f})':h=5:color=#00D66C@0.95:t=fill,"
        f"{sub_filter}[vout]"
    )

    cmd.extend([
        '-filter_complex', ';'.join(vf_complex),
        '-map', '[vout]',
        '-map', f'{audio_idx}:a',
        '-t', f"{target_dur:.2f}",
        '-r', '30',
        '-c:v', 'libx264',
        '-preset', 'medium',
        '-crf', '20',
        '-pix_fmt', 'yuv420p',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-movflags', '+faststart',
        str(output_mp4),
    ])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg animated_reel falhou (code {res.returncode}): {res.stderr[-700:]}")
    finally:
        for f in (tmp_sub, hi_cover):
            if f.exists():
                try:
                    f.unlink()
                except Exception:
                    pass

    logger.info("🎬 Vídeo 9:16 Full-Bleed (animated_reel) renderizado: %s (%.1fs)", output_mp4, target_dur)
    return output_mp4
