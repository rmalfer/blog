"""
Publicador Oficial TikTok Content Posting API v2 (@umfuturoproximonews).

Suporta:
- Renovação automática de OAuth2 access_token via refresh_token.
- Upload binário direto em chunks (FILE_UPLOAD) — não exige domínio verificado para o vídeo.
- Modo inteligente ('auto' | 'direct' | 'inbox'):
    * 'direct' (/v2/post/publish/video/init/): publica 100% automático como PUBLIC_TO_EVERYONE
      assim que o app é auditado pelo TikTok (ou SELF_ONLY em modo teste de auditoria).
    * 'inbox' (/v2/post/publish/inbox/video/init/): envia o vídeo pronto para as notificações/rascunhos
      do app TikTok de @umfuturoproximonews, permitindo publicar como PÚBLICO com 1 toque mesmo antes
      da auditoria do app ser concluída pelo TikTok!
"""

import logging
import math
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional
import requests

logger = logging.getLogger(__name__)

TIKTOK_API_BASE = 'https://open.tiktokapis.com/v2'
DEFAULT_CHUNK_SIZE = 10 * 1024 * 1024  # 10 MB


class TikTokPublisher:
    """Cliente oficial para TikTok Content Posting API v2."""

    def __init__(
        self,
        client_key: str = '',
        client_secret: str = '',
        access_token: str = '',
        refresh_token: str = '',
        expires_at: float = 0.0,
        on_token_refreshed: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.client_key = (client_key or '').strip()
        self.client_secret = (client_secret or '').strip()
        self.access_token = (access_token or '').strip()
        self.refresh_token = (refresh_token or '').strip()
        self.expires_at = float(expires_at or 0.0)
        self.on_token_refreshed = on_token_refreshed

    def is_configured(self) -> bool:
        return bool(self.access_token or (self.refresh_token and self.client_key and self.client_secret))

    def ensure_valid_token(self) -> str:
        """Renova o access_token automaticamente caso esteja expirado ou próximo de expirar."""
        now = time.time()
        if self.access_token and (self.expires_at == 0 or now < self.expires_at - 300):
            return self.access_token

        if not (self.refresh_token and self.client_key and self.client_secret):
            if self.access_token:
                return self.access_token
            raise ValueError("TikTok não autenticado. Execute: python main_social.py auth --platform tiktok")

        logger.info("🔄 Renovando access_token do TikTok via refresh_token...")
        res = requests.post(
            f"{TIKTOK_API_BASE}/oauth/token/",
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            data={
                'client_key': self.client_key,
                'client_secret': self.client_secret,
                'grant_type': 'refresh_token',
                'refresh_token': self.refresh_token,
            },
            timeout=20,
        )
        res.raise_for_status()
        tok = res.json()
        if 'access_token' not in tok:
            raise RuntimeError(f"Falha ao renovar token TikTok: {tok}")

        self.access_token = tok['access_token']
        self.refresh_token = tok.get('refresh_token', self.refresh_token)
        self.expires_at = time.time() + float(tok.get('expires_in', 86400))

        if self.on_token_refreshed:
            self.on_token_refreshed({
                'access_token': self.access_token,
                'refresh_token': self.refresh_token,
                'expires_at': self.expires_at,
                'open_id': tok.get('open_id', ''),
                'scope': tok.get('scope', ''),
            })
        return self.access_token

    def get_user_info(self) -> Dict[str, Any]:
        token = self.ensure_valid_token()
        res = requests.get(
            f"{TIKTOK_API_BASE}/user/info/",
            headers={'Authorization': f'Bearer {token}'},
            params={'fields': 'open_id,union_id,avatar_url,display_name,username'},
            timeout=15,
        )
        if res.ok:
            return (res.json().get('data') or {}).get('user') or res.json()
        return {'status_code': res.status_code, 'raw': res.text}

    def query_creator_info(self) -> Dict[str, Any]:
        token = self.ensure_valid_token()
        res = requests.post(
            f"{TIKTOK_API_BASE}/post/publish/creator_info/query/",
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json; charset=UTF-8',
            },
            timeout=15,
        )
        if not res.ok:
            logger.warning("Aviso em creator_info/query (%d): %s", res.status_code, res.text)
            return {}
        return (res.json().get('data') or {})

    def publish_video(
        self,
        video_path: Path,
        caption: str,
        mode: str = 'auto',
        poll_status: bool = True,
    ) -> Dict[str, Any]:
        """
        Envia um vídeo MP4 9:16 para o TikTok:
        - mode='auto': consulta creator_info; se PUBLIC_TO_EVERYONE estiver liberado, usa Direct Post público;
          caso contrário (app ainda não auditado), envia para Inbox/Rascunhos do app TikTok (para o criador
          publicar como Público em 1 toque), com fallback para Direct Post SELF_ONLY.
        - mode='direct': força /v2/post/publish/video/init/
        - mode='inbox': força /v2/post/publish/inbox/video/init/
        """
        token = self.ensure_valid_token()
        video_path = Path(video_path).resolve()
        video_size = video_path.stat().st_size

        # Regra oficial de chunking do TikTok: arquivos <= 64MB vão em 1 único chunk igual ao tamanho total
        if video_size <= 64 * 1024 * 1024:
            chunk_size = video_size
            total_chunks = 1
        else:
            chunk_size = DEFAULT_CHUNK_SIZE
            total_chunks = math.ceil(video_size / chunk_size)

        source_info = {
            'source': 'FILE_UPLOAD',
            'video_size': video_size,
            'chunk_size': chunk_size,
            'total_chunk_count': total_chunks,
        }

        creator_info = {}
        if mode in ('auto', 'direct'):
            creator_info = self.query_creator_info()

        privacy_options = creator_info.get('privacy_level_options') or []
        can_post_public = 'PUBLIC_TO_EVERYONE' in privacy_options

        chosen_mode = mode
        if mode == 'auto':
            chosen_mode = 'direct' if can_post_public else 'inbox'

        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json; charset=UTF-8',
        }

        init_data = None
        final_privacy = 'INBOX_DRAFT'

        if chosen_mode == 'inbox':
            logger.info("📤 Enviando vídeo para a Inbox do app TikTok (@umfuturoproximonews)...")
            init_res = requests.post(
                f"{TIKTOK_API_BASE}/post/publish/inbox/video/init/",
                headers=headers,
                json={'source_info': source_info},
                timeout=30,
            )
            if init_res.ok and (init_res.json().get('error') or {}).get('code') in ('ok', None):
                init_data = init_res.json().get('data') or {}
            elif mode == 'auto':
                logger.warning(
                    "Escopo video.upload (inbox) não disponível (%s). Usando Direct Post SELF_ONLY.",
                    init_res.text[:200],
                )
                chosen_mode = 'direct'
            else:
                raise RuntimeError(f"Erro ao iniciar upload Inbox TikTok ({init_res.status_code}): {init_res.text}")

        if chosen_mode == 'direct' and not init_data:
            final_privacy = 'PUBLIC_TO_EVERYONE' if can_post_public else 'SELF_ONLY'
            logger.info("📤 Iniciando Direct Post no TikTok (privacy=%s)...", final_privacy)
            body = {
                'post_info': {
                    'title': caption[:2200],
                    'privacy_level': final_privacy,
                    'disable_duet': False,
                    'disable_comment': False,
                    'disable_stitch': False,
                },
                'source_info': source_info,
            }
            init_res = requests.post(
                f"{TIKTOK_API_BASE}/post/publish/video/init/",
                headers=headers,
                json=body,
                timeout=30,
            )
            err_code = (init_res.json().get('error') or {}).get('code') if init_res.text else None
            if not init_res.ok or err_code not in ('ok', None):
                if mode == 'auto' and err_code == 'unaudited_client_can_only_post_to_private_accounts':
                    logger.warning(
                        "App TikTok ainda não auditado para Direct Post em conta pública. "
                        "Alternando automaticamente para Inbox (/v2/post/publish/inbox/video/init/)..."
                    )
                    chosen_mode = 'inbox'
                    final_privacy = 'INBOX_DRAFT'
                    inbox_res = requests.post(
                        f"{TIKTOK_API_BASE}/post/publish/inbox/video/init/",
                        headers=headers,
                        json={'source_info': source_info},
                        timeout=30,
                    )
                    if not inbox_res.ok or (inbox_res.json().get('error') or {}).get('code') not in ('ok', None):
                        raise RuntimeError(f"Erro no fallback Inbox TikTok ({inbox_res.status_code}): {inbox_res.text}")
                    init_data = inbox_res.json().get('data') or {}
                else:
                    raise RuntimeError(f"Erro em TikTok Direct Post init ({init_res.status_code}): {init_res.text}")
            else:
                init_data = init_res.json().get('data') or {}

        publish_id = init_data.get('publish_id')
        upload_url = init_data.get('upload_url')
        if not publish_id or not upload_url:
            raise RuntimeError(f"Resposta TikTok sem publish_id/upload_url: {init_data}")

        # Faz upload binário sequencial dos chunks
        with open(video_path, 'rb') as vf:
            for chunk_idx in range(total_chunks):
                start_byte = chunk_idx * chunk_size
                data_bytes = vf.read(chunk_size)
                end_byte = start_byte + len(data_bytes) - 1
                put_headers = {
                    'Content-Type': 'video/mp4',
                    'Content-Length': str(len(data_bytes)),
                    'Content-Range': f"bytes {start_byte}-{end_byte}/{video_size}",
                }
                put_res = requests.put(upload_url, headers=put_headers, data=data_bytes, timeout=180)
                if put_res.status_code not in (200, 201, 206):
                    raise RuntimeError(
                        f"Falha no PUT do vídeo no TikTok (chunk {chunk_idx + 1}/{total_chunks}, "
                        f"HTTP {put_res.status_code}): {put_res.text}"
                    )

        status_result = {}
        if poll_status:
            status_result = self._poll_publish_status(publish_id, token)

        logger.info(
            "✅ Upload TikTok concluído! Modo: %s | Privacidade: %s | Publish ID: %s",
            chosen_mode, final_privacy, publish_id,
        )
        return {
            'publish_id': publish_id,
            'mode': chosen_mode,
            'privacy_level': final_privacy,
            'status': status_result.get('status', 'UPLOADED'),
            'publicaly_available_post_id': status_result.get('publicaly_available_post_id', []),
        }

    def _poll_publish_status(self, publish_id: str, token: str, max_wait: int = 90) -> Dict[str, Any]:
        deadline = time.time() + max_wait
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json; charset=UTF-8',
        }
        while time.time() < deadline:
            time.sleep(5)
            r = requests.post(
                f"{TIKTOK_API_BASE}/post/publish/status/fetch/",
                headers=headers,
                json={'publish_id': publish_id},
                timeout=15,
            )
            if r.ok:
                data = r.json().get('data') or {}
                st = (data.get('status') or '').upper()
                if st in ('PUBLISH_COMPLETE', 'SEND_TO_USER_INBOX'):
                    return data
                if st == 'FAILED':
                    raise RuntimeError(f"Processamento TikTok falhou: {data}")
                logger.info("⏳ TikTok processando vídeo (publish_id=%s, status=%s)...", publish_id, st)
        return {'status': 'PROCESSING_ASYNC', 'publish_id': publish_id}
