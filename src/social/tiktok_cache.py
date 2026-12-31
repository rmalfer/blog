"""
Cache local curto (TTL padrão 45 min) para leitura pública do perfil TikTok via yt-dlp.

Evita que o `run_daily.bat` dispare múltiplas requisições seguidas ao perfil público do TikTok
(passo 4: sync Muse + passo 6: AI Content Intelligence), prevenindo HTTP 429 Too Many Requests.
"""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
CACHE_FILE = BASE_DIR / 'data' / 'social' / 'tiktok_profile_cache.json'


def fetch_tiktok_public_entries_cached(
    handle: str = 'umfuturoproximonews',
    max_entries: int = 30,
    ttl_minutes: int = 45,
) -> List[Dict[str, Any]]:
    """
    Retorna lista de entradas públicas (`extract_flat`) do perfil TikTok, reaproveitando
    cache local se consultado nos últimos `ttl_minutes` minutos.
    Em caso de falha temporária (ex.: HTTP 429), faz fallback para o último cache salvo.
    """
    clean_handle = (handle or 'umfuturoproximonews').strip().lstrip('@')
    now_ts = datetime.now(timezone.utc).timestamp()

    cached_data: Dict[str, Any] = {}
    if CACHE_FILE.exists():
        try:
            cached_data = json.loads(CACHE_FILE.read_text(encoding='utf-8'))
        except Exception:
            cached_data = {}

    entry_bucket = cached_data.get(clean_handle) if isinstance(cached_data, dict) else None
    if isinstance(entry_bucket, dict):
        saved_at = float(entry_bucket.get('saved_at_ts') or 0)
        saved_entries = entry_bucket.get('entries') or []
        if saved_entries and (now_ts - saved_at) < (ttl_minutes * 60):
            logger.debug(
                "Reutilizando cache TikTok (@%s, %d vídeos, idade %.0fs).",
                clean_handle, len(saved_entries), now_ts - saved_at,
            )
            return saved_entries[:max_entries]

    # Consulta ao vivo via yt-dlp
    try:
        import yt_dlp

        opts = {
            'extract_flat': True,
            'playlistend': max_entries,
            'skip_download': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
            'socket_timeout': 12,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f'https://www.tiktok.com/@{clean_handle}', download=False)
        raw_entries = [e for e in ((info or {}).get('entries') or []) if isinstance(e, dict)]

        if raw_entries:
            compact_entries: List[Dict[str, Any]] = []
            for e in raw_entries:
                compact_entries.append({
                    'id': e.get('id'),
                    'title': e.get('title'),
                    'description': e.get('description'),
                    'url': e.get('url'),
                    'webpage_url': e.get('webpage_url'),
                    'duration': e.get('duration'),
                    'timestamp': e.get('timestamp'),
                    'view_count': e.get('view_count'),
                    'like_count': e.get('like_count'),
                    'comment_count': e.get('comment_count'),
                    'repost_count': e.get('repost_count'),
                })
            if not isinstance(cached_data, dict):
                cached_data = {}
            cached_data[clean_handle] = {
                'saved_at_ts': now_ts,
                'saved_at_iso': datetime.now(timezone.utc).isoformat(),
                'entries': compact_entries,
            }
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            CACHE_FILE.write_text(json.dumps(cached_data, ensure_ascii=False, indent=2), encoding='utf-8')
            return compact_entries[:max_entries]
    except Exception as err:
        logger.debug("Aviso ao consultar perfil público TikTok (@%s) via yt-dlp: %s", clean_handle, err)

    # Fallback para o último cache salvo (mesmo expirado) se a consulta ao vivo falhou/429
    if isinstance(entry_bucket, dict) and entry_bucket.get('entries'):
        return list(entry_bucket['entries'])[:max_entries]
    return []
