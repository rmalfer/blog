"""
Construtor Audiovisual Social (9:16 Reels/TikTok + Capa Vertical + Carrossel 4:5).

Gera ativos de padrão broadcast para @umfuturoproximonews:
- Cabeçalho escuro (#0A0A0A) com identidade 'UM FUTURO.PRÓXIMO', badge esmeralda (#00D66C),
  tag da editoria e TÍTULO DA MATÉRIA ACIMA da janela de vídeo.
- Locução neural em português do Brasil (edge-tts) + legendas .srt curtas sincronizadas por frase/palavra.
- 3 modos de vídeo 9:16 (1080x1920, H.264 yuv420p, 30fps, AAC 192k):
    1) video_clip: vídeo real recortado centralizado + ambient blur + ducking do áudio original + locução
    2) google_flow: vídeo cinematográfico do Google Flow centralizado + locução + legendas
    3) animated_reel: movimento Ken Burns fluido sobre imagem real + card de destaques na metade final + locução
- Carrossel editorial de 3 slides (1080x1350, 4:5) e Capa de Reel (1080x1920).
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

# Geometria 9:16 (1080x1920)
VIDEO_W = 1080
VIDEO_H = 1920
HEADER_H = 500          # 0..500: Marca + Editoria + Título da Matéria Acima
VIEWPORT_Y = 500        # 500..1450: Janela principal do vídeo/animação (1080x950)
VIEWPORT_H = 950
FOOTER_Y = 1450         # 1450..1920: Zona limpa de legendas + Barra CTA para o portal


def _load_font(bold: bool = False, black: bool = False, size: int = 36) -> ImageFont.FreeTypeFont:
    fonts_dir = Path(r'C:\Windows\Fonts')
    candidates = []
    if black:
        candidates = ['seguibl.ttf', 'arialbd.ttf', 'impact.ttf', 'segoeuib.ttf']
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
        # Verifica se aponta para o próprio domínio e já existe em public/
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

    # Fallback para capas hospedadas por categoria em public/images/covers/
    fallback = PUBLIC_DIR / 'images' / 'covers' / f"{cat_slug}-1.webp"
    if fallback.exists():
        return fallback
    any_cover = list((PUBLIC_DIR / 'images' / 'covers').glob('*.webp'))
    if any_cover:
        return any_cover[0]

    # Cria imagem sólida elegante em último caso
    slug = article.get('slug') or 'cover'
    generated = OUTPUT_DIR / slug / 'fallback_cover.jpg'
    generated.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (1200, 675), COLOR_CARD_DARK).save(generated, format='JPEG')
    return generated


def _draw_brand_logo(draw: ImageDraw.ImageDraw, x: int, y: int, handle: str = '@umfuturoproximonews'):
    """Desenha o cabeçalho institucional 'UM FUTURO.PRÓXIMO' + handle oficial."""
    # Ícone quadrado verde-esmeralda com 'U'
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


def render_9x16_frame_overlay(
    headline: str,
    category_name: str,
    dest_png: Path,
    portal_domain: str = 'umfuturoproximo.com.br',
    social_handle: str = '@umfuturoproximonews',
) -> Path:
    """
    Gera um PNG RGBA 1080x1920 com:
    - Topo opaco (0..500px) contendo marca, categoria e TÍTULO DA MATÉRIA ACIMA
    - Centro transparente (500..1450px) onde o vídeo real ou animação aparece
    - Rodapé opaco (1450..1920px) com área limpa para legendas queimadas e barra CTA pro site
    """
    canvas = Image.new('RGBA', (VIDEO_W, VIDEO_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # Fundo superior e inferior
    draw.rectangle([0, 0, VIDEO_W, HEADER_H], fill=(10, 10, 10, 255))
    draw.rectangle([0, FOOTER_Y, VIDEO_W, VIDEO_H], fill=(10, 10, 10, 255))

    # Faixa superior verde-esmeralda de assinatura visual
    draw.rectangle([0, 0, VIDEO_W, 10], fill=(*COLOR_EMERALD, 255))

    # Linhas divisórias esmeralda da janela de vídeo
    draw.rectangle([0, HEADER_H - 4, VIDEO_W, HEADER_H], fill=(*COLOR_EMERALD, 255))
    draw.rectangle([0, FOOTER_Y, VIDEO_W, FOOTER_Y + 4], fill=(*COLOR_EMERALD, 255))

    pad_x = 56
    _draw_brand_logo(draw, pad_x, 52, handle=social_handle)

    # Pill da categoria alinhada à direita/abaixo
    cat_label = (category_name or 'TECNOLOGIA').upper()
    font_cat = _load_font(black=True, size=21)
    cbox = draw.textbbox((0, 0), cat_label, font=font_cat)
    cw = (cbox[2] - cbox[0]) + 34
    ch = 40
    cx = pad_x
    cy = 126
    draw.rounded_rectangle([cx, cy, cx + cw, cy + ch], radius=8, fill=(*COLOR_EMERALD_DARK, 255), outline=(*COLOR_EMERALD, 255), width=2)
    draw.text((cx + 17, cy + 7), cat_label, font=font_cat, fill=COLOR_EMERALD)

    # Manchete acima do vídeo — ajusta fonte automaticamente (34px..50px) para caber em até 4 linhas
    max_text_w = VIDEO_W - (pad_x * 2)
    chosen_font = _load_font(black=True, size=48)
    lines: List[str] = []
    for fsize in (50, 46, 42, 38, 35):
        f_try = _load_font(black=True, size=fsize)
        wrapped = _wrap_text(draw, headline, f_try, max_text_w)
        if len(wrapped) <= 4:
            chosen_font = f_try
            lines = wrapped
            break
    if not lines:
        chosen_font = _load_font(black=True, size=34)
        lines = _wrap_text(draw, headline, chosen_font, max_text_w)[:4]

    line_h = int(chosen_font.size * 1.22)
    total_text_h = len(lines) * line_h
    avail_top = 182
    avail_bottom = HEADER_H - 22
    start_y = avail_top + max(0, ((avail_bottom - avail_top) - total_text_h) // 2)

    for i, line in enumerate(lines):
        ly = start_y + i * line_h
        draw.text((pad_x, ly), line, font=chosen_font, fill=COLOR_WHITE)

    # Rodapé: Zona 1455..1675 fica livre para as legendas dinâmicas!
    # Barra CTA posicionada em 1685..1825 (acima da barra inferior da UI do TikTok/Reels)
    cta_y1, cta_y2 = 1690, 1828
    draw.rounded_rectangle(
        [pad_x, cta_y1, VIDEO_W - pad_x, cta_y2],
        radius=20,
        fill=(20, 24, 22, 255),
        outline=(*COLOR_EMERALD, 255),
        width=2,
    )
    # Bolinha pulsante verde
    draw.ellipse([pad_x + 26, cta_y1 + 30, pad_x + 42, cta_y1 + 46], fill=(*COLOR_EMERALD, 255))

    font_cta_top = _load_font(black=True, size=22)
    font_cta_url = _load_font(black=True, size=29)
    font_cta_sub = _load_font(bold=True, size=20)

    draw.text((pad_x + 56, cta_y1 + 22), "MATÉRIA COMPLETA NO PORTAL:", font=font_cta_top, fill=COLOR_MUTED)
    draw.text((pad_x + 56, cta_y1 + 54), portal_domain, font=font_cta_url, fill=COLOR_EMERALD)
    draw.text((pad_x + 56, cta_y1 + 95), f"Acesse pelo link clicável na bio {social_handle}", font=font_cta_sub, fill=COLOR_WHITE)

    dest_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest_png, format='PNG')
    return dest_png


def render_highlights_overlay_card(
    bullets: List[str],
    dest_png: Path,
) -> Path:
    """
    Gera um card semi-transparente 1080x950 com os 3 pontos-chave da notícia,
    exibido na segunda metade do modo 'animated_reel' para aumentar retenção visual.
    """
    card = Image.new('RGBA', (VIDEO_W, VIEWPORT_H), (10, 12, 11, 205))
    draw = ImageDraw.Draw(card)

    pad_x = 64
    draw.rounded_rectangle([pad_x, 58, pad_x + 18, 76], radius=4, fill=(*COLOR_EMERALD, 255))
    font_tag = _load_font(black=True, size=24)
    draw.text((pad_x + 30, 52), "PONTOS-CHAVE DA REPORTAGEM", font=font_tag, fill=COLOR_EMERALD)

    font_bullet = _load_font(bold=True, size=31)
    font_num = _load_font(black=True, size=28)

    curr_y = 128
    for idx, b in enumerate(bullets[:3], start=1):
        lines = _wrap_text(draw, b, font_bullet, VIDEO_W - (pad_x * 2) - 96)[:3]
        box_h = max(130, len(lines) * 40 + 48)
        if curr_y + box_h > VIEWPORT_H - 35:
            break

        draw.rounded_rectangle(
            [pad_x, curr_y, VIDEO_W - pad_x, curr_y + box_h],
            radius=18,
            fill=(24, 28, 26, 238),
            outline=(0, 214, 108, 130),
            width=2,
        )
        # Número em círculo esmeralda
        cx, cy = pad_x + 24, curr_y + 26
        draw.rounded_rectangle([cx, cy, cx + 46, cy + 46], radius=12, fill=(*COLOR_EMERALD, 255))
        draw.text((cx + 14, cy + 4), str(idx), font=font_num, fill=COLOR_BG_DARK)

        ty = curr_y + 22
        for line in lines:
            draw.text((pad_x + 88, ty), line, font=font_bullet, fill=COLOR_WHITE)
            ty += 40

        curr_y += box_h + 24

    dest_png.parent.mkdir(parents=True, exist_ok=True)
    card.save(dest_png, format='PNG')
    return dest_png


def render_reel_cover(
    cover_image_path: Path,
    frame_overlay_png: Path,
    dest_jpg: Path,
) -> Path:
    """Gera a imagem de capa 1080x1920 do Reel para o grid do Instagram/TikTok."""
    bg = Image.new('RGBA', (VIDEO_W, VIDEO_H), (*COLOR_BG_DARK, 255))
    photo = Image.open(cover_image_path).convert('RGB')
    fitted = ImageOps.fit(photo, (VIDEO_W, VIEWPORT_H), method=Image.Resampling.LANCZOS)
    bg.paste(fitted.convert('RGBA'), (0, VIEWPORT_Y))

    overlay = Image.open(frame_overlay_png).convert('RGBA')
    composed = Image.alpha_composite(bg, overlay).convert('RGB')
    dest_jpg.parent.mkdir(parents=True, exist_ok=True)
    composed.save(dest_jpg, format='JPEG', quality=92)
    return dest_jpg


def render_carousel_slides(
    cover_image_path: Path,
    script_pkg: Dict[str, Any],
    out_dir: Path,
    portal_domain: str = 'umfuturoproximo.com.br',
    social_handle: str = '@umfuturoproximonews',
) -> List[Path]:
    """
    Gera um carrossel editorial 4:5 (1080x1350) de 3 slides para Feed do Instagram / Photo Mode:
    - Slide 1: Foto em destaque + degradê + categoria + manchete
    - Slide 2: 3 pontos-chave numerados da análise
    - Slide 3: Chamada editorial para leitura completa no portal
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
    # Degradê escuro superior e inferior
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


async def _synthesize_tts_and_srt_async(
    text: str,
    audio_dest: Path,
    srt_dest: Path,
    voice: str = 'pt-BR-AntonioNeural',
    rate: str = '+6%',
) -> bool:
    """
    Gera narração neural em pt-BR via edge-tts 7.x e constrói legendas .srt curtas
    (agrupadas a cada 4-6 palavras) para leitura dinâmica estilo TikTok/Reels.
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

    # Se o serviço retornou SentenceBoundary, interpola os timestamps palavra por palavra dentro de cada frase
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

    if word_events:
        srt_content = _build_punchy_srt_from_words(word_events, max_words_per_cue=5, max_chars_per_cue=32)
        srt_dest.write_text(srt_content, encoding='utf-8')
        return True

    # Fallback: divide proporcionalmente pela duração real do áudio em blocos curtos de 5 palavras
    dur = probe_video_info(audio_dest)['duration'] or 18.0
    srt_dest.write_text(_build_fallback_srt(clean_text, dur), encoding='utf-8')
    return True


def _format_srt_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _build_punchy_srt_from_words(
    words: List[Dict[str, Any]],
    max_words_per_cue: int = 5,
    max_chars_per_cue: int = 34,
) -> str:
    cues = []
    group: List[Dict[str, Any]] = []
    curr_chars = 0

    for w in words:
        w_txt = w['text']
        if group and (
            len(group) >= max_words_per_cue
            or (curr_chars + 1 + len(w_txt)) > max_chars_per_cue
            or group[-1]['text'].endswith(('.', '!', '?', ':', ';'))
        ):
            cues.append((group[0]['start'], group[-1]['end'], " ".join(x['text'] for x in group)))
            group = []
            curr_chars = 0
        group.append(w)
        curr_chars += len(w_txt) + (1 if curr_chars else 0)

    if group:
        cues.append((group[0]['start'], group[-1]['end'], " ".join(x['text'] for x in group)))

    blocks = []
    for idx, (st, en, txt) in enumerate(cues, start=1):
        en_safe = max(st + 0.35, en)
        if idx < len(cues):
            en_safe = min(en_safe, cues[idx][0] - 0.02) if cues[idx][0] > st + 0.2 else en_safe
        blocks.append(f"{idx}\n{_format_srt_ts(st)} --> {_format_srt_ts(en_safe)}\n{txt}\n")
    return "\n".join(blocks)


def _build_fallback_srt(text: str, total_duration: float) -> str:
    words = text.split()
    chunks = [" ".join(words[i:i + 5]) for i in range(0, len(words), 5)]
    if not chunks:
        return ""
    step = total_duration / len(chunks)
    blocks = []
    for idx, ch in enumerate(chunks, start=1):
        st = (idx - 1) * step
        en = min(total_duration, idx * step - 0.04)
        blocks.append(f"{idx}\n{_format_srt_ts(st)} --> {_format_srt_ts(max(st + 0.3, en))}\n{ch}\n")
    return "\n".join(blocks)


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

    # Fallback resiliente com gTTS (pt-BR) caso o endpoint da Microsoft gire versão de token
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
        srt_dest.write_text(_build_fallback_srt(clean_text, dur), encoding='utf-8')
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
    voicebox_model_size: str = '1.7B',
    voicebox_language: str = 'pt',
    voicebox_speed: float = 1.04,
) -> Dict[str, Any]:
    """
    Orquestrador unificado de narração + legendas .srt sincronizadas:
    - tts_provider='voicebox': sintetiza na sua voz clonada (Qwen3-TTS headless)
      + acabamento acústico FFmpeg + timestamps palavra-a-palavra via faster-whisper (GPU).
      Se houver qualquer falha, faz fallback seguro para Edge-TTS.
    - tts_provider='edge': usa diretamente Edge-TTS neural.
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

            # Alinha legendas palavra-a-palavra com a fala clonada via faster-whisper local
            word_events = extract_word_timestamps_whisper(
                audio_dest,
                language=voicebox_language,
                reference_text=clean_text,
            )
            if word_events:
                srt_content = _build_punchy_srt_from_words(word_events, max_words_per_cue=5, max_chars_per_cue=32)
            else:
                dur = probe_video_info(audio_dest)['duration'] or 18.0
                srt_content = _build_fallback_srt(clean_text, dur)
            srt_dest.write_text(srt_content, encoding='utf-8')

            return {
                'ok': True,
                'provider_used': 'voicebox',
                'voice_label': f"{voicebox_profile} (Qwen3-TTS {voicebox_model_size})",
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
        'meta': {},
    }


def _escape_ffmpeg_subpath(path: Path) -> str:
    """Formata caminho Windows para o filtro subtitles='' do FFmpeg sem quebrar no 'C:'."""
    return str(path.resolve()).replace('\\', '/').replace(':', '\\:').replace("'", r"\'")


def render_vertical_video_from_clip(
    source_video: Path,
    frame_overlay_png: Path,
    narration_mp3: Path,
    subtitles_srt: Path,
    output_mp4: Path,
    duck_original_audio: float = 0.14,
) -> Path:
    """
    Compõe o vídeo 9:16 (1080x1920) para os modos 'video_clip' e 'google_flow':
    - Faz loop suave ou corte do vídeo-fonte para casar com a duração exata da narração.
    - Preenche a janela central (1080x950 em y=500) com fundo ambient blur + vídeo nítido centralizado.
    - Aplica o frame institucional com título da matéria acima e CTA abaixo.
    - Desenha barra de progresso esmeralda e queima as legendas dinâmicas na zona limpa inferior.
    """
    audio_info = probe_video_info(narration_mp3)
    vid_info = probe_video_info(source_video)
    target_dur = max(6.0, audio_info['duration'] + 0.6)

    # Copia o SRT para um arquivo temporário curto caso o caminho tenha caracteres especiais
    tmp_srt = Path(tempfile.gettempdir()) / f"ufp_sub_{os.getpid()}.srt"
    shutil.copyfile(subtitles_srt, tmp_srt)
    srt_escaped = _escape_ffmpeg_subpath(tmp_srt)

    # No estilo ASS (PlayRes default 384x288), Alignment=2 (bottom-center) com MarginV=44
    # posiciona a legenda exatamente na faixa limpa entre a janela do vídeo (y=1450) e o card CTA (y=1690)!
    sub_style = (
        "FontName=Segoe UI Black,FontSize=11,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,"
        "Outline=2,Shadow=1,Bold=1,Alignment=2,MarginV=39"
    )

    cmd = ['ffmpeg', '-y']
    # Se o clipe for mais curto que a narração (ex: vídeo de 8s do Google Flow), faz loop contínuo!
    if 0 < vid_info['duration'] < target_dur:
        cmd.extend(['-stream_loop', '-1'])
    cmd.extend(['-i', str(source_video)])
    cmd.extend(['-i', str(frame_overlay_png)])
    cmd.extend(['-i', str(narration_mp3)])

    vf_complex = [
        # Fundo ambient blur 1080x950
        f"[0:v]scale={VIDEO_W}:{VIEWPORT_H}:force_original_aspect_ratio=increase,"
        f"crop={VIDEO_W}:{VIEWPORT_H},boxblur=24:4,eq=brightness=-0.22:saturation=1.15[vbg]",
        # Vídeo principal nítido ajustado sem cortar cabeças/bordas dentro de 1080x950
        f"[0:v]scale={VIDEO_W}:{VIEWPORT_H}:force_original_aspect_ratio=decrease[vfg]",
        "[vbg][vfg]overlay=(W-w)/2:(H-h)/2[vport]",
        # Posiciona o viewport na tela 1080x1920 em y=500
        f"color=c=#0A0A0A:s={VIDEO_W}x{VIDEO_H}:r=30[base]",
        f"[base][vport]overlay=0:{VIEWPORT_Y}:shortest=1[vstaged]",
        # Sobrepõe o cabeçalho com Título Acima + Rodapé CTA
        "[vstaged][1:v]overlay=0:0[vframed]",
        # Barra de progresso verde-esmeralda na base do vídeo (y=1444..1450)
        f"[vframed]drawbox=x=0:y={FOOTER_Y - 6}:w='iw*min(1,t/{target_dur:.2f})':h=6:color=#00D66C@1.0:t=fill,"
        f"subtitles='{srt_escaped}':force_style='{sub_style}'[vout]",
    ]

    if vid_info.get('has_audio') and duck_original_audio > 0.01:
        vf_complex.append(f"[0:a]volume={duck_original_audio:.2f}[aorig]")
        vf_complex.append("[2:a]volume=1.05[avoice]")
        vf_complex.append("[avoice][aorig]amix=inputs=2:duration=first:dropout_transition=2[aout]")
        audio_map = '[aout]'
    else:
        audio_map = '2:a'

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
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg falhou (code {res.returncode}): {res.stderr[-600:]}")
    finally:
        if tmp_srt.exists():
            try:
                tmp_srt.unlink()
            except Exception:
                pass

    logger.info("🎬 Vídeo 9:16 (clipe) renderizado: %s (%.1fs)", output_mp4, target_dur)
    return output_mp4


def render_animated_news_reel(
    cover_image_path: Path,
    frame_overlay_png: Path,
    highlights_overlay_png: Path,
    narration_mp3: Path,
    subtitles_srt: Path,
    output_mp4: Path,
) -> Path:
    """
    Compõe o vídeo 9:16 (1080x1920) para o modo 'animated_reel' (padrão diário quando só há foto):
    - Prepara a foto em alta resolução e aplica movimento cinematográfico Ken Burns (zoom + pan fluido 30fps).
    - Na segunda metade do vídeo (ex: após 52% da duração), faz fade-in suave do card de 3 Pontos-Chave
      sobre a imagem em movimento para manter retenção máxima até o CTA final!
    - Aplica cabeçalho com título acima, barra de progresso esmeralda, locução pt-BR e legendas sincronizadas.
    """
    audio_info = probe_video_info(narration_mp3)
    target_dur = max(12.0, audio_info['duration'] + 0.6)
    total_frames = int(math.ceil(target_dur * 30)) + 15
    highlights_start = round(target_dur * 0.50, 2)
    highlights_end = round(max(highlights_start + 2.0, target_dur - 0.5), 2)

    # Prepara imagem base oversampled (1620x1425, proporção exata de 1080x950) para zoompan sem serrilhado
    work_dir = output_mp4.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    hi_cover = work_dir / '_kenburns_source.jpg'
    src_im = Image.open(cover_image_path).convert('RGB')
    src_im = ImageOps.fit(src_im, (1620, 1425), method=Image.Resampling.LANCZOS)
    src_im.save(hi_cover, format='JPEG', quality=95)

    tmp_srt = Path(tempfile.gettempdir()) / f"ufp_anim_{os.getpid()}.srt"
    shutil.copyfile(subtitles_srt, tmp_srt)
    srt_escaped = _escape_ffmpeg_subpath(tmp_srt)

    sub_style = (
        "FontName=Segoe UI Black,FontSize=11,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,"
        "Outline=2,Shadow=1,Bold=1,Alignment=2,MarginV=39"
    )

    vf_complex = [
        # Ken Burns suave (zoom 1.0 -> 1.16 com leve deslocamento horizontal/vertical)
        f"[0:v]zoompan=z='min(zoom+0.00032,1.16)':"
        f"x='iw/2-(iw/zoom/2)+((iw-iw/zoom)*0.22*sin(on/95))':"
        f"y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s={VIDEO_W}x{VIEWPORT_H}:fps=30[vkb]",
        # Card de destaques entra com fade suave na metade final do vídeo
        f"[2:v]format=rgba,fade=t=in:st={highlights_start}:d=0.45:alpha=1,"
        f"fade=t=out:st={highlights_end}:d=0.35:alpha=1[vhcard]",
        f"[vkb][vhcard]overlay=0:0:enable='between(t,{highlights_start},{target_dur:.2f})'[vport]",
        f"color=c=#0A0A0A:s={VIDEO_W}x{VIDEO_H}:r=30:d={target_dur:.2f}[base]",
        f"[base][vport]overlay=0:{VIEWPORT_Y}:shortest=1[vstaged]",
        "[vstaged][1:v]overlay=0:0[vframed]",
        f"[vframed]drawbox=x=0:y={FOOTER_Y - 6}:w='iw*min(1,t/{target_dur:.2f})':h=6:color=#00D66C@1.0:t=fill,"
        f"subtitles='{srt_escaped}':force_style='{sub_style}'[vout]",
    ]

    cmd = [
        'ffmpeg', '-y',
        '-loop', '1', '-i', str(hi_cover),
        '-i', str(frame_overlay_png),
        '-loop', '1', '-i', str(highlights_overlay_png),
        '-i', str(narration_mp3),
        '-filter_complex', ';'.join(vf_complex),
        '-map', '[vout]',
        '-map', '3:a',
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
    ]

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg animated_reel falhou (code {res.returncode}): {res.stderr[-600:]}")
    finally:
        for f in (tmp_srt, hi_cover):
            if f.exists():
                try:
                    f.unlink()
                except Exception:
                    pass

    logger.info("🎬 Vídeo 9:16 (animated_reel) renderizado: %s (%.1fs)", output_mp4, target_dur)
    return output_mp4
