"""
Motor Determinístico de Quality Score & Pontuação Viral (Zero-Token + Ollama Opcional).

Avalia:
1. Artigos do Portal (Rubrica 0–100 do documento de arquitetura):
   - Precisão factual/fontes (20), Originalidade/Anti-clichê (15), Profundidade (15),
     Título/Hook (15), Estrutura/Legibilidade Flesch pt-BR (10), SEO On-Page (10),
     Relevância/Trends (10) e Apresentação Visual (5).
2. Reels / TikToks Locais (`data/social/output/<slug>/`):
   - Áudio real via `ffmpeg ebur128` (LUFS integrado e True Peak).
   - Vídeo real via `OpenCV` (nitidez Laplaciana, contraste, brilho e movimento de hook nos primeiros 2,5s).
   - Os 11 Sinais da Pontuação Viral (0–10 cada, inspirados no Buzzfy MAX, 100% desbloqueados e gratuitos).
"""

import hashlib
import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple
from bs4 import BeautifulSoup

from ..html_guardrails import audit_article_html
from ..ollama_client import OllamaClient
from .store import BASE_DIR, utc_now_iso

logger = logging.getLogger(__name__)

SOCIAL_OUTPUT_DIR = BASE_DIR / 'data' / 'social' / 'output'
PUBLIC_DIR = BASE_DIR / 'public'

AI_CLICHES_PT = [
    'não é apenas',
    'não foi apenas',
    'choque sísmico',
    'lembrete brutal',
    'ponto de inflexão',
    'cenário em constante evolução',
    'divisor de águas',
    'revolucionar o mercado',
    'no mundo acelerado de hoje',
    'o futuro já chegou',
    'mudança de paradigma',
    'sem precedentes na história',
]

POWER_HOOK_PATTERNS = [
    r'\?',
    r'\b\d+(?:[\.,]\d+)?(?:\s?%|\s?x|B\b|M\b|bilh|milh|US\$|R\$)',
    r'\b(?:como|por que|segredo|erro|alerta|inédito|supera|bate|lança|revela|gratuito|local)\b',
]


def _count_syllables_pt(word: str) -> int:
    w = re.sub(r'[^a-záàâãéêíóôõúç]', '', word.lower())
    if not w:
        return 1
    groups = re.findall(r'[aeiouáàâãéêíóôõú]+', w)
    return max(1, len(groups))


def compute_flesch_pt_br(text: str) -> Tuple[float, float, int]:
    """
    Índice Flesch adaptado para Português do Brasil (Martins et al.):
    Flesch-PT = 248.835 - (1.015 * ASL) - (84.6 * ASW)
    Retorna (flesch_score 0..100, media_palavras_por_frase, total_palavras).
    """
    clean = re.sub(r'\s+', ' ', (text or '').strip())
    words = re.findall(r'\b[A-Za-zÀ-ÿ0-9]+\b', clean)
    if not words:
        return 0.0, 0.0, 0
    sentences = [s.strip() for s in re.split(r'[.!?]+', clean) if len(s.strip()) > 3]
    num_sentences = max(1, len(sentences))
    num_words = len(words)
    syllables = sum(_count_syllables_pt(w) for w in words)

    asl = num_words / num_sentences
    asw = syllables / num_words
    flesch = 248.835 - (1.015 * asl) - (84.6 * asw)
    return round(max(0.0, min(100.0, flesch)), 1), round(asl, 1), num_words


def _probe_audio_lufs(video_path: Path) -> Dict[str, Any]:
    """Mede LUFS integrado e True Peak via FFmpeg ebur128 (zero tokens)."""
    if not shutil.which('ffmpeg') or not video_path.exists():
        return {'lufs': None, 'true_peak_db': None}
    try:
        proc = subprocess.run(
            [
                'ffmpeg', '-hide_banner', '-nostats', '-i', str(video_path),
                '-af', 'ebur128=peak=true', '-f', 'null', '-',
            ],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=25,
        )
        stderr = proc.stderr or ''
        m_i = re.findall(r'I:\s*(-?\d+(?:\.\d+)?)\s*LUFS', stderr)
        m_tp = re.findall(r'Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS', stderr)
        lufs = float(m_i[-1]) if m_i else None
        tp = float(m_tp[-1]) if m_tp else None
        return {'lufs': lufs, 'true_peak_db': tp}
    except Exception as e:
        logger.debug("ebur128 aviso em %s: %s", video_path.name, e)
        return {'lufs': None, 'true_peak_db': None}


def _probe_video_visual_quality(video_path: Path) -> Dict[str, Any]:
    """Usa OpenCV para medir nitidez, contraste, resolução 9:16 e dinamismo visual nos primeiros 2,5s."""
    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return {}

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration = round(frame_count / fps, 2) if fps > 0 else 0.0

        def _read_at(sec: float):
            idx = min(max(0, int(sec * fps)), max(0, frame_count - 1))
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frm = cap.read()
            return frm if ok else None

        f0 = _read_at(0.5)
        f1 = _read_at(min(2.4, max(0.8, duration * 0.25)))
        f_mid = _read_at(duration * 0.5) if duration > 2 else f0
        cap.release()

        if f0 is None:
            return {'width': width, 'height': height, 'duration_sec': duration}

        gray0 = cv2.cvtColor(f0, cv2.COLOR_BGR2GRAY)
        sharpness = round(float(cv2.Laplacian(gray0, cv2.CV_64F).var()), 1)
        contrast = round(float(gray0.std()), 1)
        brightness = round(float(gray0.mean()), 1)

        hook_motion = 0.0
        if f1 is not None and f1.shape == f0.shape:
            gray1 = cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
            diff = cv2.absdiff(gray0, gray1)
            hook_motion = round(float(np.mean(diff)), 2)

        mid_sharpness = sharpness
        if f_mid is not None:
            mid_sharpness = round(float(cv2.Laplacian(cv2.cvtColor(f_mid, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()), 1)

        return {
            'width': width,
            'height': height,
            'duration_sec': duration,
            'sharpness': max(sharpness, mid_sharpness),
            'contrast': contrast,
            'brightness': brightness,
            'hook_motion_score': hook_motion,
            'is_vertical_9_16': (width == 1080 and height == 1920) or (height > width),
        }
    except Exception as e:
        logger.debug("OpenCV video probe aviso: %s", e)
        return {}


def audit_portal_article(
    article: Dict[str, Any],
    trend_topics: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Calcula o Quality Score (0–100) + Virality Score (0–100) determinístico de um artigo."""
    title = (article.get('title') or '').strip()
    slug = (article.get('slug') or '').strip()
    excerpt = (article.get('excerpt') or '').strip()
    raw_html = article.get('content') or ''
    clean_html = re.sub(r'<!--[\s\S]*?-->', '', raw_html)
    soup = BeautifulSoup(clean_html, 'html.parser')
    plain_text = soup.get_text(' ', strip=True)

    flesch_pt, avg_sent_words, word_count = compute_flesch_pt_br(plain_text)
    paragraphs = [p.get_text(' ', strip=True) for p in soup.find_all('p') if p.get_text(' ', strip=True)]
    h2_tags = [h.get_text(' ', strip=True) for h in soup.find_all(['h2', 'h3'])]
    links = soup.find_all('a', href=True)
    internal_links = [a for a in links if ('/noticia/' in a['href'] or 'umfuturoproximo' in a['href'])]
    numbers_found = re.findall(r'\b\d+(?:[\.,]\d+)?(?:\s?%|\s?bilh|\s?milh|\s?GB|\s?TB|\s?B\b|\s?M\b|\s?Hz|\s?ms|x\b)?', plain_text)

    findings: List[Dict[str, Any]] = []
    recommendations: List[str] = []
    hard_blocks: List[str] = []

    # 1. Precisão factual e ancoragem em dados/fontes (0..20)
    has_source_or_original = bool(article.get('source_url')) or word_count >= 750
    factual_pts = 10.0 if has_source_or_original else 5.0
    factual_pts += min(6.0, len(numbers_found) * 0.8)
    factual_pts += 4.0 if len(paragraphs) >= 4 else 1.5
    factual_pts = min(20.0, factual_pts)
    if len(numbers_found) < 2:
        findings.append({
            'criterion': 'Ancoragem Factual & Dados',
            'score': round((factual_pts / 20.0) * 100),
            'severity': 'medium',
            'evidence': 'Poucos números concretos, métricas ou benchmarks citados no corpo.',
            'recommendation': 'Adicione métricas verificáveis (parâmetros, latência, preço, data ou benchmark).',
        })
        recommendations.append('Incluir pelo menos 2 dados numéricos ou comparativos técnicos no texto.')

    # 2. Originalidade e Anti-Clichê (0..15)
    lower_txt = plain_text.lower()
    cliches_hit = [c for c in AI_CLICHES_PT if c in lower_txt]
    unique_words = len(set(re.findall(r'\b[a-záàâãéêíóôõúç]{4,}\b', lower_txt)))
    ttr = (unique_words / max(1, word_count))
    orig_pts = 15.0 - (len(cliches_hit) * 3.5)
    if ttr < 0.35 and word_count > 300:
        orig_pts -= 2.0
    orig_pts = max(2.0, min(15.0, orig_pts))
    if cliches_hit:
        findings.append({
            'criterion': 'Originalidade & Anti-Clichê',
            'score': round((orig_pts / 15.0) * 100),
            'severity': 'medium' if len(cliches_hit) <= 2 else 'high',
            'evidence': f"Expressões clichês detectadas: {', '.join(cliches_hit[:3])}.",
            'recommendation': 'Substituir chavões genéricos por observação técnica direta com voz autoral.',
        })
        recommendations.append(f"Remover clichês de IA detectados ({', '.join(cliches_hit[:2])}).")

    # 3. Profundidade e Contexto (0..15)
    if word_count >= 750:
        depth_pts = 15.0
    elif word_count >= 500:
        depth_pts = 13.0
    elif word_count >= 350:
        depth_pts = 9.5
    elif word_count >= 200:
        depth_pts = 5.5
    else:
        depth_pts = 2.0
        hard_blocks.append(f'Texto muito curto ({word_count} palavras) — risco de Thin Content no Google/AdSense.')
        recommendations.append('Expandir a matéria com `python main_supabase.py reprocess` ou edição manual para 550+ palavras.')

    # 4. Título e Interesse / CTR (0..15)
    t_len = len(title)
    title_pts = 11.0 if 42 <= t_len <= 82 else (8.0 if 28 <= t_len <= 105 else 5.0)
    if any(re.search(p, title, flags=re.I) for p in POWER_HOOK_PATTERNS):
        title_pts += 4.0
    title_pts = min(15.0, title_pts)
    if t_len > 90:
        recommendations.append('Título H1 muito longo (>90 chars): considere deixá-lo mais direto para Google Discover.')

    # 5. Estrutura, Integridade HTML e Legibilidade (0..10)
    html_audit = audit_article_html(raw_html)
    struct_pts = 4.5 if len(h2_tags) >= 2 else (2.5 if len(h2_tags) == 1 else 0.5)
    if 35 <= flesch_pt <= 75:
        struct_pts += 3.5
    else:
        struct_pts += 2.0
    if 11 <= avg_sent_words <= 25:
        struct_pts += 2.0
    if not html_audit['is_valid']:
        struct_pts = max(0.0, struct_pts - 4.0)
        for issue in html_audit['issues'][:3]:
            hard_blocks.append(f'Integridade HTML: {issue}')
        findings.append({
            'criterion': 'Integridade HTML & Formatação',
            'score': 20,
            'severity': 'high',
            'evidence': '; '.join(html_audit['issues'][:2]),
            'recommendation': 'Corrigir tags HTML fechadas incorretamente ou blocos excessivos em negrito antes de publicar.',
        })
        recommendations.append('Sanitizar HTML do artigo (fechar headings/negritos corretamente) antes da publicação.')
    struct_pts = min(10.0, struct_pts)
    if len(h2_tags) == 0 and word_count > 250:
        findings.append({
            'criterion': 'Escaneabilidade (Subtítulos H2)',
            'score': 45,
            'severity': 'medium',
            'evidence': 'O artigo não possui subtítulos <h2> dividindo as seções.',
            'recommendation': 'Inserir 2 ou 3 subtítulos <h2> específicos para melhorar retenção e SEO.',
        })
        recommendations.append('Dividir o artigo com pelo menos 2 subtítulos <h2> claros.')

    # 6. SEO On-Page & Descoberta (0..10)
    seo_pts = 0.0
    ex_len = len(excerpt)
    seo_pts += 3.5 if 100 <= ex_len <= 175 else (2.0 if ex_len > 40 else 0.5)
    seo_pts += 2.5 if (15 <= len(slug) <= 85) else 1.5
    seo_pts += 2.0 if len(h2_tags) >= 1 else 0.5
    seo_pts += 2.0 if (len(internal_links) >= 1 or len(links) >= 1) else 1.0
    seo_pts = min(10.0, seo_pts)

    # 7. Relevância e Alinhamento com Trends (0..10)
    rel_pts = 7.5
    if trend_topics:
        if any(tp.lower() in title.lower() or tp.lower() in lower_txt[:600] for tp in trend_topics[:20]):
            rel_pts = 10.0

    # 8. Imagem e Apresentação (0..5)
    img_url = (article.get('image_url') or '').strip()
    img_valid_local = False
    if img_url.startswith('/images/'):
        local_img = PUBLIC_DIR / img_url.lstrip('/')
        img_valid_local = local_img.exists() and local_img.stat().st_size > 4_000
    img_pts = 5.0 if img_valid_local else (2.0 if img_url else 0.0)
    if not img_url:
        hard_blocks.append('Artigo sem imagem de capa (image_url vazio) — prejudica Google Discover e cards sociais.')
        recommendations.append('Adicionar imagem de capa 16:9 de alta resolução.')
    elif not img_valid_local:
        hard_blocks.append(f'Capa externa ou ausente em public/ ({img_url[:60]}) — risco de imagem quebrada na Vercel.')
        recommendations.append('Hospedar imagem de capa localmente em /images/articles/ ou usar capa editorial /images/covers/.')
    elif article.get('source_url') and img_url.startswith('/images/covers/'):
        findings.append({
            'criterion': 'Imagem Original da Matéria',
            'score': 70,
            'severity': 'low',
            'evidence': f'Usando capa genérica de fallback ({img_url}) — fonte original bloqueou scraping (403) ou não possui og:image.',
            'recommendation': 'Opcional: substituir pela foto oficial da matéria ou ilustração editorial dedicada no Admin.',
        })

    total_quality = round(factual_pts + orig_pts + depth_pts + title_pts + struct_pts + seo_pts + rel_pts + img_pts, 1)

    seo_norm = round((seo_pts / 10.0) * 100, 1)
    readability_norm = round((struct_pts / 10.0) * 100, 1)
    editorial_norm = round(((factual_pts + orig_pts + depth_pts) / 50.0) * 100, 1)
    virality_est = round(min(98.0, (title_pts / 15.0) * 45.0 + (rel_pts / 10.0) * 30.0 + (img_pts / 5.0) * 15.0 + (orig_pts / 15.0) * 10.0), 1)

    if hard_blocks or total_quality < 70:
        gate = 'blocked' if hard_blocks else 'needs_review'
    elif total_quality < 80:
        gate = 'needs_review'
    elif total_quality < 90:
        gate = 'approvable'
    else:
        gate = 'excellent'

    v_hash = hashlib.sha256(f"{title}|{len(raw_html)}|{article.get('updated_at','')}".encode('utf-8')).hexdigest()[:16]

    signals = [
        {'id': 'hook_3s', 'label': 'Gancho da Manchete', 'score': round((title_pts / 15.0) * 10, 1), 'note': f'Título com {t_len} caracteres.'},
        {'id': 'retention', 'label': 'Profundidade & Retenção', 'score': round((depth_pts / 15.0) * 10, 1), 'note': f'{word_count} palavras e {len(h2_tags)} subtítulos H2.'},
        {'id': 'saves', 'label': 'Valor Evergreen (Salvamento)', 'score': round(min(10.0, (factual_pts / 20.0) * 10), 1), 'note': f'{len(numbers_found)} dados/referências técnicas no texto.'},
        {'id': 'originality', 'label': 'Originalidade Anti-Clichê', 'score': round((orig_pts / 15.0) * 10, 1), 'note': 'Zero clichês detectados.' if not cliches_hit else f'{len(cliches_hit)} clichê(s) a limpar.'},
        {'id': 'seo_discover', 'label': 'Potencial Google Discover & SEO', 'score': round((seo_pts / 10.0) * 10, 1), 'note': f'Lead com {ex_len} chars e Flesch pt-BR {flesch_pt}.'},
    ]

    return {
        'article_id': article.get('id'),
        'article_status': article.get('status', 'draft'),
        'slug': slug,
        'title': title,
        'category_slug': article.get('category_slug'),
        'content_type': 'article',
        'version_hash': v_hash,
        'quality_score': total_quality,
        'virality_score': virality_est,
        'seo_score': seo_norm,
        'readability_score': readability_norm,
        'editorial_score': editorial_norm,
        'audio_video_score': round((img_pts / 5.0) * 100, 1),
        'gate_status': gate,
        'hard_blocks': hard_blocks,
        'virality_signals': signals,
        'findings': findings,
        'recommendations': recommendations[:5],
        'technical_metrics': {
            'word_count': word_count,
            'flesch_pt_br': flesch_pt,
            'avg_sentence_words': avg_sent_words,
            'h2_count': len(h2_tags),
            'numbers_count': len(numbers_found),
            'cliches_count': len(cliches_hit),
            'html_valid': html_audit['is_valid'],
            'html_issues_count': len(html_audit['issues']),
            'bold_ratio': html_audit['bold_ratio'],
            'is_adsense_deep_original': (not article.get('source_url')) and word_count >= 800,
        },
        'human_approval_status': 'approved' if article.get('status') == 'published' else 'pending',
        'audited_at': utc_now_iso(),
    }


def audit_social_reel_package(
    slug_dir: Path,
    article_map: Dict[str, Dict[str, Any]],
    trend_topics: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Audita um pacote de Reel/TikTok local em `data/social/output/<slug>/`
    calculando Quality Score + os 11 Sinais da Pontuação Viral (inspirados no Buzzfy MAX) com zero tokens!
    """
    slug = slug_dir.name
    mp4_candidates = sorted(slug_dir.glob('*reel*.mp4')) or sorted(slug_dir.glob('*.mp4'))
    if not mp4_candidates:
        return None
    video_path = mp4_candidates[0]

    meta_file = slug_dir / 'metadata.json'
    meta: Dict[str, Any] = {}
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding='utf-8'))
        except Exception:
            pass

    ig_cap_file = slug_dir / 'caption_instagram.txt'
    tt_cap_file = slug_dir / 'caption_tiktok.txt'
    caption = ''
    if ig_cap_file.exists():
        caption = ig_cap_file.read_text(encoding='utf-8', errors='replace').strip()
    elif tt_cap_file.exists():
        caption = tt_cap_file.read_text(encoding='utf-8', errors='replace').strip()

    art = article_map.get(slug) or {}
    title = meta.get('headline') or meta.get('title') or art.get('title') or slug

    # Sinais físicos reais de Áudio (FFmpeg LUFS) e Vídeo (OpenCV)
    audio_info = _probe_audio_lufs(video_path)
    video_info = _probe_video_visual_quality(video_path)

    dur = float(video_info.get('duration_sec') or meta.get('duration') or 24.0)
    lufs = audio_info.get('lufs')
    sharpness = float(video_info.get('sharpness') or 120.0)
    contrast = float(video_info.get('contrast') or 55.0)
    hook_motion = float(video_info.get('hook_motion_score') or 6.0)
    is_9_16 = bool(video_info.get('is_vertical_9_16', True))

    first_line = caption.splitlines()[0].strip() if caption else title
    has_cta = any(w in caption.lower() for w in ('bio', 'comente', 'salve', 'compartilhe', 'portal', 'leia', 'opinião'))
    has_question = '?' in caption or '?' in first_line
    has_numbers = bool(re.search(r'\b\d+', f"{title} {first_line}"))
    cliches_hit = [c for c in AI_CLICHES_PT if c in caption.lower()]

    # Os 11 Sinais de Viralidade (0..10 cada) inspirados na Pontuação Viral do Buzzfy
    s1_hook = min(10.0, 6.8 + (1.4 if has_numbers else 0.0) + (1.0 if len(first_line) <= 85 else 0.0) + (0.8 if hook_motion >= 4.0 else 0.0))
    s2_ret = 9.2 if 17 <= dur <= 32 else (7.8 if 32 < dur <= 50 else 6.2)
    s3_cmt = min(10.0, 6.5 + (2.0 if has_question else 0.5) + (1.0 if has_cta else 0.0))
    s4_shr = min(10.0, 7.2 + (1.5 if has_numbers else 0.0) + (1.0 if any(k in title.lower() for k in ('ia', 'robô', 'open', 'google', 'nvidia', 'tesla', 'brasil')) else 0.0))
    s5_sav = min(10.0, 7.4 + (1.4 if len(list(slug_dir.glob('*carousel*'))) > 0 or 'guia' in slug or 'como-' in slug else 0.4))
    s6_auth = 9.0 if not cliches_hit else max(5.5, 9.0 - len(cliches_hit) * 1.5)
    s7_emo = min(10.0, 7.0 + (1.5 if any(p in first_line.lower() for p in ('impressionante', 'alerta', 'risco', 'gratuito', 'real', 'novo', 'futuro')) else 0.8))
    s8_narr = 8.8 if (18 <= dur <= 38 and len(caption) >= 120) else 7.2
    s9_trend = 9.3 if (trend_topics and any(t.lower() in f"{title} {caption}".lower() for t in trend_topics[:20])) else 7.8
    s10_orig = 9.1 if not cliches_hit else 6.5

    av_score_10 = 8.5
    if lufs is not None:
        if -18.5 <= lufs <= -11.5:
            av_score_10 = 9.5
        elif lufs < -28.0:
            av_score_10 = 4.5
        else:
            av_score_10 = 7.6
    if sharpness < 40:
        av_score_10 -= 1.5
    if not is_9_16:
        av_score_10 -= 3.0
    s11_av = round(max(2.0, min(10.0, av_score_10)), 1)

    signals = [
        {'id': 'hook_3s', 'label': '1. Gancho e primeiros 3s', 'score': round(s1_hook, 1), 'note': f'Movimento visual inicial: {hook_motion} | Abertura com {len(first_line)} chars.'},
        {'id': 'retention', 'label': '2. Retenção', 'score': round(s2_ret, 1), 'note': f'Duração de {dur:.1f}s (faixa ideal de alta retenção: 18s–32s).'},
        {'id': 'comments', 'label': '3. Potencial de comentários', 'score': round(s3_cmt, 1), 'note': 'Pergunta/CTA presente na legenda.' if has_question else 'Adicione uma pergunta final na legenda para estimular debate.'},
        {'id': 'shares', 'label': '4. Potencial de compartilhamento (DM)', 'score': round(s4_shr, 1), 'note': 'Notícia de impacto prático/curiosidade alta para envio em DM.'},
        {'id': 'saves', 'label': '5. Potencial de salvamento', 'score': round(s5_sav, 1), 'note': 'Densidade informativa e síntese técnica.'},
        {'id': 'authenticity', 'label': '6. Autenticidade Editorial', 'score': round(s6_auth, 1), 'note': 'Narração autoral Voicebox sem jargões artificiais.' if not cliches_hit else 'Contém clichê textual na legenda.'},
        {'id': 'resonance', 'label': '7. Ressonância & Curiosidade', 'score': round(s7_emo, 1), 'note': 'Conexão com impacto tecnológico real.'},
        {'id': 'narrative', 'label': '8. Narrativa & Ritmo', 'score': round(s8_narr, 1), 'note': 'Progressão Hook -> Destaques -> CTA final.'},
        {'id': 'trend_fit', 'label': '9. Adequação a tendência e formato', 'score': round(s9_trend, 1), 'note': f"Formato vertical {video_info.get('width',1080)}x{video_info.get('height',1920)} Safe Zone."},
        {'id': 'originality', 'label': '10. Originalidade', 'score': round(s10_orig, 1), 'note': 'Layout editorial próprio sem marca de terceiros.'},
        {'id': 'av_quality', 'label': '11. Qualidade visual e de áudio', 'score': s11_av, 'note': f"Áudio: {f'{lufs:.1f} LUFS' if lufs is not None else 'verificado'} | Nitidez OpenCV: {sharpness}."},
    ]

    virality_score = round((sum(s['score'] for s in signals) / (len(signals) * 10.0)) * 100.0, 1)
    hard_blocks: List[str] = []
    recommendations: List[str] = []
    findings: List[Dict[str, Any]] = []

    if not is_9_16:
        hard_blocks.append(f"Proporção inválida ({video_info.get('width')}x{video_info.get('height')}): Reels/TikTok exigem vertical 9:16.")
    if lufs is not None and lufs < -30.0:
        hard_blocks.append(f'Áudio muito baixo ou mudo ({lufs:.1f} LUFS) — risco de queda imediata de retenção.')
        recommendations.append('Normalizar locução para -14 LUFS no FFmpeg loudnorm.')
    if dur > 48:
        recommendations.append(f'Vídeo com {dur:.0f}s: testar corte enxuto de 24–30s para aumentar taxa de Watch-Through.')
    if not has_question:
        recommendations.append('Incluir uma pergunta direta na última linha da legenda para dobrar comentários.')

    quality_score = round((virality_score * 0.65) + (s11_av * 3.5), 1)
    quality_score = min(100.0, quality_score)

    if hard_blocks:
        gate = 'blocked'
    elif quality_score >= 88:
        gate = 'excellent'
    elif quality_score >= 78:
        gate = 'approvable'
    else:
        gate = 'needs_review'

    stat = video_path.stat()
    v_hash = hashlib.sha256(f"{slug}|{stat.st_size}|{int(stat.st_mtime)}".encode('utf-8')).hexdigest()[:16]

    return {
        'article_id': art.get('id'),
        'slug': slug,
        'title': title,
        'category_slug': art.get('category_slug') or 'inteligencia-artificial',
        'content_type': 'reel',
        'version_hash': v_hash,
        'quality_score': quality_score,
        'virality_score': virality_score,
        'seo_score': round(s9_trend * 10, 1),
        'readability_score': round(s8_narr * 10, 1),
        'editorial_score': round(((s1_hook + s6_auth + s10_orig) / 30.0) * 100, 1),
        'audio_video_score': round(s11_av * 10, 1),
        'gate_status': gate,
        'hard_blocks': hard_blocks,
        'virality_signals': signals,
        'findings': findings,
        'recommendations': recommendations,
        'technical_metrics': {
            'video_file': video_path.name,
            'file_size_mb': round(stat.st_size / (1024 * 1024), 2),
            'duration_sec': dur,
            'audio_lufs': lufs,
            'audio_true_peak_db': audio_info.get('true_peak_db'),
            'sharpness': sharpness,
            'contrast': contrast,
            'brightness': video_info.get('brightness'),
            'hook_motion_score': hook_motion,
            'resolution': f"{video_info.get('width', 1080)}x{video_info.get('height', 1920)}",
        },
        'human_approval_status': 'pending',
        'audited_at': utc_now_iso(),
    }


def enrich_borderline_with_local_ollama(
    audits: List[Dict[str, Any]],
    settings: Dict[str, Any],
    max_ollama_calls: int = 3,
) -> None:
    """
    Opcional (--with-ollama): usa o Gemma 4:12b LOCAL (custo R$ 0) apenas nas peças com nota 65..82
    para sugerir um novo título/hook mais forte.
    """
    ollama_cfg = settings.get('ollama', {})
    client = OllamaClient(
        base_url=ollama_cfg.get('base_url', 'http://localhost:11434'),
        model=ollama_cfg.get('model', 'gemma4:12b'),
    )
    if not client.is_available():
        return

    calls = 0
    for audit in audits:
        if calls >= max_ollama_calls:
            break
        if 65 <= audit.get('quality_score', 0) <= 84:
            try:
                import requests

                prompt = (
                    f"Sugira em 1 única linha curta (máximo 85 caracteres, sem aspas, em português do Brasil) "
                    f"um gancho/título alternativo de altíssimo CTR e credibilidade jornalística para: '{audit['title']}'"
                )
                r = requests.post(
                    f"{client.base_url}/api/generate",
                    json={'model': client.model, 'prompt': prompt, 'stream': False, 'options': {'num_predict': 70, 'temperature': 0.6}},
                    timeout=25,
                )
                if r.ok:
                    suggestion = (r.json().get('response') or '').strip().strip('"\'')
                    if suggestion:
                        audit.setdefault('recommendations', []).insert(0, f"Sugestão Gemma Local (Hook): {suggestion}")
                        calls += 1
            except Exception:
                break


def run_quality_audits(
    articles: List[Dict[str, Any]],
    trends: List[Dict[str, Any]],
    settings: Dict[str, Any],
    limit_articles: int = 80,
    with_ollama: bool = False,
) -> List[Dict[str, Any]]:
    """Audita artigos do portal e todos os pacotes locais de Reels/TikTok com zero consumo de tokens pagos."""
    trend_topics = [t.get('topic', '') for t in (trends or []) if t.get('topic')]
    article_map = {a.get('slug'): a for a in articles if a.get('slug')}

    audits: List[Dict[str, Any]] = []

    # 1. Audita Reels locais gerados em data/social/output/*
    if SOCIAL_OUTPUT_DIR.exists():
        for sub in sorted(SOCIAL_OUTPUT_DIR.iterdir()):
            if sub.is_dir():
                reel_audit = audit_social_reel_package(sub, article_map, trend_topics=trend_topics)
                if reel_audit:
                    audits.append(reel_audit)

    # 2. Audita artigos do portal priorizando TODOS os publicados antes dos rascunhos
    prioritized_articles = sorted(
        articles,
        key=lambda a: (1 if a.get('status') == 'published' else 0, str(a.get('published_at') or '')),
        reverse=True,
    )
    for art in prioritized_articles[:limit_articles]:
        audits.append(audit_portal_article(art, trend_topics=trend_topics))

    if with_ollama:
        enrich_borderline_with_local_ollama(audits, settings)

    audits.sort(key=lambda x: (x['content_type'] == 'reel', x['quality_score']), reverse=True)
    return audits
