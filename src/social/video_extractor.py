"""
Extrator e recortador inteligente de vídeos de matérias jornalísticas.

Suporta:
1. Vídeos pré-gerados no Google Flow (data/social/flow_inbox/<slug>.mp4) ou caminho local.
2. Links explícitos de vídeo (YouTube, X/Twitter, Vimeo, MP4 direto) vindos da coluna K da planilha ou CLI.
3. Descoberta automática de vídeos embutidos na página da notícia original (og:video, <video>, iframe YouTube).
4. Recorte automático do trecho mais relevante (pulando telas estáticas iniciais ou usando legendas + Ollama)
   compatível com a duração da narração em português.
"""

import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FLOW_INBOX_DIR = BASE_DIR / 'data' / 'social' / 'flow_inbox'
VIDEO_CACHE_DIR = BASE_DIR / 'data' / 'social' / 'cache'

HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/124.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7',
}

DIRECT_VIDEO_HOSTS = (
    'youtube.com',
    'youtu.be',
    'vimeo.com',
    'twitter.com',
    'x.com',
    'tiktok.com',
    'dailymotion.com',
    'streamable.com',
)

IGNORED_VIDEO_PATTERNS = (
    'doubleclick',
    'googlesyndication',
    'adservice',
    'taboola',
    'outbrain',
    'pixel',
    'logo',
    'spinner',
    'loading',
)


def probe_video_info(file_path: Path) -> Dict[str, Any]:
    """Obtém duração, largura, altura e presença de áudio via ffprobe."""
    if not file_path or not Path(file_path).exists():
        return {'duration': 0.0, 'width': 0, 'height': 0, 'has_audio': False}

    cmd = [
        'ffprobe', '-v', 'error',
        '-show_entries', 'format=duration:stream=codec_type,width,height',
        '-of', 'json',
        str(file_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        data = json.loads(res.stdout or '{}')
        duration = float(data.get('format', {}).get('duration') or 0.0)
        width, height = 0, 0
        has_audio = False
        for stream in data.get('streams', []):
            ctype = stream.get('codec_type')
            if ctype == 'video' and width == 0:
                width = int(stream.get('width') or 0)
                height = int(stream.get('height') or 0)
            elif ctype == 'audio':
                has_audio = True
        return {
            'duration': duration,
            'width': width,
            'height': height,
            'has_audio': has_audio,
        }
    except Exception as e:
        logger.warning("Falha no ffprobe para %s: %s", file_path, e)
        return {'duration': 0.0, 'width': 0, 'height': 0, 'has_audio': False}


def is_direct_video_url(url: str) -> bool:
    if not url or not url.startswith(('http://', 'https://')):
        return False
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    if path.endswith(('.mp4', '.webm', '.mov', '.m3u8')):
        return True
    if any(h in host for h in ('youtube.com', 'youtu.be', 'vimeo.com', 'streamable.com')):
        return True
    if any(h in host for h in ('twitter.com', 'x.com')) and '/status/' in path:
        return True
    return False


def discover_embedded_video_url(article_source_url: str, timeout: int = 8) -> Optional[str]:
    """
    Inspeciona o HTML da notícia de referência em busca de vídeo real da matéria
    (og:video, <video src>, ou iframe do YouTube/Vimeo dentro do corpo do artigo).
    """
    if not article_source_url or not article_source_url.startswith(('http://', 'https://')):
        return None

    if is_direct_video_url(article_source_url):
        return article_source_url

    try:
        resp = requests.get(article_source_url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if resp.status_code != 200:
            return None
        html = resp.text
        base_url = resp.url
    except Exception as e:
        logger.debug("Não foi possível inspecionar HTML para vídeo em '%s': %s", article_source_url, e)
        return None

    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')

        # 1. Meta tags Open Graph / Twitter Player Stream
        for prop in ('og:video:secure_url', 'og:video', 'og:video:url', 'twitter:player:stream'):
            tag = soup.find('meta', property=prop) or soup.find('meta', attrs={'name': prop})
            if tag and tag.get('content'):
                candidate = urljoin(base_url, tag['content'].strip())
                if _is_valid_candidate_video(candidate):
                    logger.info("🎬 Vídeo detectado via meta [%s]: %s", prop, candidate)
                    return candidate

        # Restringe busca de tags ao container editorial principal para evitar anúncios de rodapé
        main_scope = soup.find('article') or soup.find('main') or soup.body or soup

        # 2. Tags <video> / <source>
        for video_tag in main_scope.find_all('video'):
            srcs = [video_tag.get('src')] + [s.get('src') for s in video_tag.find_all('source')]
            for raw_src in srcs:
                if not raw_src:
                    continue
                candidate = urljoin(base_url, raw_src.strip())
                if _is_valid_candidate_video(candidate) and candidate.lower().split('?')[0].endswith(('.mp4', '.webm', '.mov')):
                    logger.info("🎬 Vídeo MP4 nativo detectado na matéria: %s", candidate)
                    return candidate

        # 3. Iframes de YouTube / Vimeo dentro da reportagem
        for iframe in main_scope.find_all('iframe'):
            raw_src = iframe.get('src') or iframe.get('data-src') or iframe.get('data-lazy-src') or ''
            if not raw_src:
                continue
            candidate = urljoin(base_url, raw_src.strip())
            yt_match = re.search(r'(?:youtube\.com/embed/|youtube-nocookie\.com/embed/)([A-Za-z0-9_-]{11})', candidate)
            if yt_match:
                yt_url = f"https://www.youtube.com/watch?v={yt_match.group(1)}"
                logger.info("🎬 Vídeo YouTube embutido detectado na matéria: %s", yt_url)
                return yt_url
            if 'player.vimeo.com/video/' in candidate:
                logger.info("🎬 Vídeo Vimeo embutido detectado na matéria: %s", candidate)
                return candidate

    except Exception as e:
        logger.debug("Erro ao analisar embeds de vídeo em '%s': %s", article_source_url, e)

    return None


def _is_valid_candidate_video(url: str) -> bool:
    if not url or not url.startswith(('http://', 'https://')):
        return False
    lower = url.lower()
    if any(bad in lower for bad in IGNORED_VIDEO_PATTERNS):
        return False
    if lower.endswith(('.swf', '.gif', '.html', '.htm')):
        return False
    return True


def find_flow_inbox_video(slug: str) -> Optional[Path]:
    """Verifica se há um vídeo gerado no Google Flow na pasta data/social/flow_inbox/."""
    FLOW_INBOX_DIR.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r'[^a-zA-Z0-9_-]', '', slug)[:80]
    for ext in ('.mp4', '.mov', '.webm'):
        exact = FLOW_INBOX_DIR / f"{slug}{ext}"
        if exact.exists() and exact.stat().st_size > 15_000:
            return exact
        if safe_slug:
            alt = FLOW_INBOX_DIR / f"{safe_slug}{ext}"
            if alt.exists() and alt.stat().st_size > 15_000:
                return alt
        # Busca parcial pelo início do slug
        prefix = slug[:32]
        if prefix:
            for p in FLOW_INBOX_DIR.glob(f"{prefix}*{ext}"):
                if p.stat().st_size > 15_000:
                    return p
    return None


def download_and_clip_video(
    video_url_or_path: str,
    slug: str,
    target_duration: float = 22.0,
    article_title: str = '',
    ollama_base_url: str = 'http://localhost:11434',
    ollama_model: str = 'gemma4:12b',
) -> Optional[Path]:
    """
    Baixa um vídeo externo (via yt-dlp ou HTTP direto) ou lê um arquivo local,
    escolhe a melhor janela temporal (evitando intros estáticas ou selecionando o melhor trecho via Ollama)
    e retorna o arquivo MP4 recortado pronto para composição 9:16.
    """
    VIDEO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r'[^a-zA-Z0-9_-]', '-', slug).strip('-')[:70] or 'clip'
    clipped_dest = VIDEO_CACHE_DIR / f"{safe_slug}_clip.mp4"

    local_candidate = Path(video_url_or_path)
    if local_candidate.exists() and local_candidate.is_file():
        raw_video = local_candidate
    else:
        raw_video = _download_video_source(video_url_or_path, safe_slug)

    if not raw_video or not raw_video.exists():
        return None

    info = probe_video_info(raw_video)
    total_dur = info['duration']
    if total_dur < 2.5 or info['width'] < 200:
        logger.warning("Vídeo descartado por duração/resolução insuficiente (%s): %s", info, raw_video)
        return None

    desired_len = max(8.0, min(target_duration + 1.5, 45.0))
    if total_dur <= desired_len + 2.0:
        return raw_video

    start_sec = _choose_best_start_offset(
        raw_video=raw_video,
        video_url=video_url_or_path,
        total_duration=total_dur,
        clip_duration=desired_len,
        article_title=article_title,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
    )

    cmd = [
        'ffmpeg', '-y',
        '-ss', f"{start_sec:.2f}",
        '-i', str(raw_video),
        '-t', f"{desired_len:.2f}",
        '-c:v', 'libx264',
        '-preset', 'fast',
        '-crf', '20',
        '-pix_fmt', 'yuv420p',
        '-c:a', 'aac',
        '-b:a', '128k',
        '-movflags', '+faststart',
        str(clipped_dest),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if res.returncode == 0 and clipped_dest.exists() and clipped_dest.stat().st_size > 15_000:
            logger.info(
                "✂️ Vídeo recortado com sucesso: %.1fs -> %.1fs (%s)",
                start_sec, start_sec + desired_len, clipped_dest.name
            )
            return clipped_dest
    except Exception as e:
        logger.warning("Erro ao recortar vídeo com FFmpeg: %s", e)

    return raw_video


def _download_video_source(url: str, safe_slug: str) -> Optional[Path]:
    """Baixa vídeo usando HTTP direto (para .mp4 simples) ou yt-dlp (para YouTube, X, embeds)."""
    raw_dest = VIDEO_CACHE_DIR / f"{safe_slug}_raw.mp4"
    if raw_dest.exists() and raw_dest.stat().st_size > 30_000:
        info = probe_video_info(raw_dest)
        if info['duration'] >= 3.0:
            return raw_dest

    clean_path = url.lower().split('?')[0]
    if clean_path.endswith(('.mp4', '.mov', '.webm')) and not any(h in url.lower() for h in ('youtube.com', 'youtu.be', 'x.com', 'twitter.com')):
        try:
            with requests.get(url, headers=HEADERS, stream=True, timeout=25) as r:
                r.raise_for_status()
                ctype = (r.headers.get('Content-Type') or '').lower()
                if 'video' in ctype or 'octet-stream' in ctype:
                    total = 0
                    with open(raw_dest, 'wb') as f:
                        for chunk in r.iter_content(chunk_size=262144):
                            if chunk:
                                f.write(chunk)
                                total += len(chunk)
                                if total > 80_000_000:  # Teto de segurança 80MB
                                    break
                    if probe_video_info(raw_dest)['duration'] >= 3.0:
                        logger.info("📥 Vídeo MP4 baixado diretamente (%d KB): %s", total // 1024, raw_dest.name)
                        return raw_dest
        except Exception as e:
            logger.debug("Download HTTP direto falhou para '%s', tentando yt-dlp: %s", url, e)

    # Usa yt-dlp para YouTube, X/Twitter, Vimeo ou players embarcados
    try:
        import yt_dlp

        out_tmpl = str(VIDEO_CACHE_DIR / f"{safe_slug}_ytdlp.%(ext)s")
        ydl_opts = {
            'format': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]',
            'merge_output_format': 'mp4',
            'outtmpl': out_tmpl,
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,
            'socket_timeout': 15,
            'max_filesize': 120 * 1024 * 1024,
            # Para vídeos muito longos (ex: keynotes de 1h), baixa apenas os primeiros 3 minutos para recorte rápido
            'download_ranges': yt_dlp.utils.download_range_func(None, [(0, 180)]),
            'force_keyframes_at_cuts': False,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        for candidate in VIDEO_CACHE_DIR.glob(f"{safe_slug}_ytdlp.*"):
            if candidate.suffix.lower() in ('.mp4', '.mkv', '.webm', '.mov') and candidate.stat().st_size > 20_000:
                if candidate != raw_dest:
                    try:
                        if raw_dest.exists():
                            raw_dest.unlink()
                        candidate.replace(raw_dest)
                    except Exception:
                        return candidate
                logger.info("📥 Vídeo baixado via yt-dlp: %s", raw_dest.name)
                return raw_dest
    except Exception as e:
        logger.warning("Não foi possível baixar vídeo '%s' via yt-dlp: %s", url, e)

    return None


def _choose_best_start_offset(
    raw_video: Path,
    video_url: str,
    total_duration: float,
    clip_duration: float,
    article_title: str = '',
    ollama_base_url: str = 'http://localhost:11434',
    ollama_model: str = 'gemma4:12b',
) -> float:
    """
    Seleciona o ponto inicial mais dinâmico do vídeo:
    - Se for um vídeo do YouTube com legendas automáticas rápidas e Ollama ativo,
      consulta o Ollama (padrão VideosExtract) para escolher o timestamp de maior impacto.
    - Caso contrário, pula vinhetas/telas pretas iniciais (ex: primeiros 4 a 8s).
    """
    max_start = max(0.0, total_duration - clip_duration - 0.5)
    if max_start <= 1.0:
        return 0.0

    # Tenta extrair capítulos ou transcrição rápida do YouTube via yt-dlp sem baixar novamente
    if article_title and any(h in (video_url or '').lower() for h in ('youtube.com', 'youtu.be')):
        try:
            import yt_dlp
            with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True}) as ydl:
                meta = ydl.extract_info(video_url, download=False)
                chapters = meta.get('chapters') or []
                if chapters:
                    lines = [
                        f"[{float(ch.get('start_time', 0)):.0f}s] {ch.get('title', '')}"
                        for ch in chapters
                        if float(ch.get('start_time', 0)) <= max_start
                    ]
                    if len(lines) >= 2:
                        resp = requests.post(
                            f"{ollama_base_url.rstrip('/')}/api/generate",
                            json={
                                'model': ollama_model,
                                'prompt': (
                                    f"Matéria: {article_title}\nCapítulos do vídeo:\n"
                                    + "\n".join(lines[:15])
                                    + "\nResponda APENAS com o número inteiro do segundo inicial mais relevante."
                                ),
                                'think': False,
                                'stream': False,
                                'options': {'temperature': 0.2, 'num_predict': 20},
                            },
                            timeout=12,
                        )
                        if resp.status_code == 200:
                            m = re.search(r'(\d+)', resp.json().get('response', ''))
                            if m:
                                chosen = float(m.group(1))
                                if 0.0 <= chosen <= max_start:
                                    return chosen
        except Exception:
            pass

    # Heurística de broadcast: pula tela de título/logo inicial (5s a 8s em vídeos > 35s)
    if total_duration >= 45.0:
        return min(6.0, max_start)
    if total_duration >= 30.0:
        return min(3.5, max_start)
    return min(1.5, max_start)
