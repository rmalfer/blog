"""
Publicador Oficial X.com (Twitter) API v2 (@umfuturoproximo).

Suporta os dois modelos oficiais de autenticação de usuário do X Developer Console:
1. OAuth 2.0 User Context com PKCE (Recomendado para apps Pay-Per-Use):
   - Escopos: tweet.read, tweet.write, users.read, media.write, offline.access
   - Renovação automática via refresh_token em `https://api.x.com/2/oauth2/token`.
2. OAuth 1.0a User Context (4 chaves direto do painel: API Key, API Secret, Access Token, Access Token Secret):
   - Assinatura automática via `requests_oauthlib.OAuth1` (não expira enquanto não for revogado).

Publicação:
- Upload de mídia nativo via X API v2 chunked endpoints:
    POST /2/media/upload/initialize
    POST /2/media/upload/{media_id}/append
    POST /2/media/upload/{media_id}/finalize
    GET  /2/media/upload?command=STATUS&media_id={media_id}
- Publicação do post via `POST https://api.x.com/2/tweets`.
- Modos de mídia: 'video' (envia o MP4 9:16), 'image' (envia a capa/slide) ou 'text' (card de link).
- Modos de link: 'inline' (link clicável no post principal) ou 'reply' (post limpo + link na resposta).
"""

import base64
import logging
from pathlib import Path
import time
from typing import Any, Callable, Dict, Optional, Tuple
import requests

logger = logging.getLogger(__name__)

X_API_BASE = 'https://api.x.com/2'
MEDIA_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB (< limite de 5 MB por segmento na API v2)

MIME_BY_EXT = {
    '.mp4': 'video/mp4',
    '.mov': 'video/quicktime',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
}


class XPublisher:
    """Cliente oficial para publicação de posts, vídeos e imagens na X API v2."""

    def __init__(
        self,
        # OAuth 2.0 (PKCE)
        client_id: str = '',
        client_secret: str = '',
        access_token: str = '',
        refresh_token: str = '',
        expires_at: float = 0.0,
        # OAuth 1.0a (4 chaves)
        api_key: str = '',
        api_secret: str = '',
        access_token_1a: str = '',
        access_token_secret_1a: str = '',
        # Metadados e callback de persistência
        username: str = '',
        on_token_refreshed: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.client_id = (client_id or '').strip()
        self.client_secret = (client_secret or '').strip()
        self.access_token = (access_token or '').strip()
        self.refresh_token = (refresh_token or '').strip()
        self.expires_at = float(expires_at or 0.0)

        self.api_key = (api_key or '').strip()
        self.api_secret = (api_secret or '').strip()
        self.access_token_1a = (access_token_1a or '').strip()
        self.access_token_secret_1a = (access_token_secret_1a or '').strip()

        self.username = (username or '').strip().lstrip('@')
        self.on_token_refreshed = on_token_refreshed

    def has_oauth2(self) -> bool:
        return bool(self.access_token or (self.refresh_token and self.client_id))

    def has_oauth1(self) -> bool:
        return bool(self.api_key and self.api_secret and self.access_token_1a and self.access_token_secret_1a)

    def auth_mode(self) -> str:
        if self.has_oauth2():
            return 'oauth2'
        if self.has_oauth1():
            return 'oauth1'
        return 'none'

    def is_configured(self) -> bool:
        return self.has_oauth2() or self.has_oauth1()

    def ensure_valid_oauth2_token(self) -> str:
        """Renova o OAuth 2.0 access_token via refresh_token quando expirado ou próximo de expirar."""
        now = time.time()
        if self.access_token and (self.expires_at == 0 or now < self.expires_at - 180):
            return self.access_token

        if not (self.refresh_token and self.client_id):
            if self.access_token:
                return self.access_token
            raise ValueError("X.com não autenticado em OAuth 2.0. Execute: python main_social.py auth --platform x")

        logger.info("🔄 Renovando access_token OAuth 2.0 do X.com...")
        headers = {'Content-Type': 'application/x-www-form-urlencoded'}
        data = {
            'grant_type': 'refresh_token',
            'refresh_token': self.refresh_token,
            'client_id': self.client_id,
        }
        if self.client_secret:
            basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode('utf-8')).decode('ascii')
            headers['Authorization'] = f"Basic {basic}"

        res = requests.post(f"{X_API_BASE}/oauth2/token", headers=headers, data=data, timeout=20)
        if not res.ok:
            raise RuntimeError(f"Falha ao renovar token X.com ({res.status_code}): {res.text}")

        tok = res.json()
        if 'access_token' not in tok:
            raise RuntimeError(f"Resposta sem access_token do X.com: {tok}")

        self.access_token = tok['access_token']
        self.refresh_token = tok.get('refresh_token', self.refresh_token)
        self.expires_at = time.time() + float(tok.get('expires_in', 7200))

        if self.on_token_refreshed:
            self.on_token_refreshed({
                'access_token': self.access_token,
                'refresh_token': self.refresh_token,
                'expires_at': self.expires_at,
                'scope': tok.get('scope', ''),
            })
        return self.access_token

    def _build_request_auth(self) -> Tuple[Dict[str, str], Any]:
        """Retorna (headers, auth_obj) para chamadas à X API v2."""
        headers = {'User-Agent': 'UmFuturoProximoSocialBot/2.0'}
        if self.has_oauth2():
            token = self.ensure_valid_oauth2_token()
            headers['Authorization'] = f"Bearer {token}"
            return headers, None
        if self.has_oauth1():
            from requests_oauthlib import OAuth1
            auth = OAuth1(
                self.api_key,
                client_secret=self.api_secret,
                resource_owner_key=self.access_token_1a,
                resource_owner_secret=self.access_token_secret_1a,
            )
            return headers, auth
        raise ValueError(
            "X.com não configurado. Configure OAuth 2.0 (python main_social.py auth --platform x) "
            "ou OAuth 1.0a (python main_social.py set-token --platform x ...)."
        )

    def get_me(self) -> Dict[str, Any]:
        """Valida credenciais e obtém username/ID da conta autenticada (@umfuturoproximo)."""
        headers, auth = self._build_request_auth()
        res = requests.get(
            f"{X_API_BASE}/users/me",
            headers=headers,
            auth=auth,
            params={'user.fields': 'id,name,username,public_metrics'},
            timeout=15,
        )
        if not res.ok:
            raise RuntimeError(f"Erro ao validar conta X.com ({res.status_code}): {res.text}")
        data = res.json().get('data') or {}
        if data.get('username'):
            self.username = data['username']
        return data

    def upload_media(
        self,
        file_path: Path,
        media_category: str = 'tweet_video',
        max_wait_seconds: int = 180,
    ) -> str:
        """
        Faz upload de vídeo (MP4) ou imagem (JPG/PNG) via X API v2 chunked media upload:
        INITIALIZE -> APPEND -> FINALIZE -> STATUS polling.
        """
        file_path = Path(file_path).resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Arquivo de mídia não encontrado para X.com: {file_path}")

        file_size = file_path.stat().st_size
        media_type = MIME_BY_EXT.get(file_path.suffix.lower(), 'application/octet-stream')
        headers, auth = self._build_request_auth()

        # 1. INITIALIZE
        logger.info("📤 X.com Media INIT (%s | %.2f MB | %s)...",
                    file_path.name, file_size / (1024 * 1024), media_category)
        init_res = requests.post(
            f"{X_API_BASE}/media/upload/initialize",
            headers={**headers, 'Content-Type': 'application/json'},
            auth=auth,
            json={
                'total_bytes': file_size,
                'media_type': media_type,
                'media_category': media_category,
            },
            timeout=30,
        )
        if not init_res.ok:
            raise RuntimeError(f"X.com Media INIT falhou ({init_res.status_code}): {init_res.text}")

        init_body = init_res.json()
        media_id = str((init_body.get('data') or {}).get('id') or init_body.get('media_id_string') or '')
        if not media_id:
            raise RuntimeError(f"X.com Media INIT não retornou media_id: {init_body}")

        # 2. APPEND (chunks <= 4 MB)
        append_url = f"{X_API_BASE}/media/upload/{media_id}/append"
        with open(file_path, 'rb') as f:
            seg_idx = 0
            while True:
                chunk = f.read(MEDIA_CHUNK_SIZE)
                if not chunk:
                    break
                app_res = requests.post(
                    append_url,
                    headers=headers,
                    auth=auth,
                    data={'segment_index': str(seg_idx)},
                    files={'media': (file_path.name, chunk, media_type)},
                    timeout=120,
                )
                if app_res.status_code not in (200, 201, 204):
                    raise RuntimeError(
                        f"X.com Media APPEND falhou no segmento {seg_idx} ({app_res.status_code}): {app_res.text}"
                    )
                seg_idx += 1

        # 3. FINALIZE
        fin_res = requests.post(
            f"{X_API_BASE}/media/upload/{media_id}/finalize",
            headers=headers,
            auth=auth,
            timeout=30,
        )
        if not fin_res.ok:
            raise RuntimeError(f"X.com Media FINALIZE falhou ({fin_res.status_code}): {fin_res.text}")

        fin_data = fin_res.json().get('data') or fin_res.json()
        proc = fin_data.get('processing_info')

        # 4. STATUS polling (vídeos / GIFs)
        deadline = time.time() + max_wait_seconds
        while proc:
            state = (proc.get('state') or '').lower()
            if state == 'succeeded':
                break
            if state == 'failed':
                raise RuntimeError(f"Processamento de mídia rejeitado pelo X.com: {proc}")
            if time.time() >= deadline:
                raise TimeoutError(f"Timeout aguardando processamento de mídia X.com (media_id={media_id})")

            wait_s = max(2, min(15, int(proc.get('check_after_secs') or 4)))
            logger.info("⏳ X.com processando vídeo (media_id=%s, state=%s, aguardando %ds)...", media_id, state, wait_s)
            time.sleep(wait_s)

            st_res = requests.get(
                f"{X_API_BASE}/media/upload",
                headers=headers,
                auth=auth,
                params={'command': 'STATUS', 'media_id': media_id},
                timeout=20,
            )
            if not st_res.ok:
                raise RuntimeError(f"Erro ao consultar status de mídia X.com ({st_res.status_code}): {st_res.text}")
            st_data = st_res.json().get('data') or st_res.json()
            proc = st_data.get('processing_info')

        logger.info("✅ Mídia pronta no X.com! media_id=%s", media_id)
        return media_id

    def publish_post(
        self,
        text: str,
        media_path: Optional[Path] = None,
        fallback_image_path: Optional[Path] = None,
        media_mode: str = 'video',
        reply_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Publica um post no X.com via `POST /2/tweets`.
        - media_mode='video': tenta anexar o MP4 (com fallback para imagem ou texto puro se falhar upload).
        - media_mode='image': anexa a capa/imagem JPG.
        - media_mode='text': envia apenas texto + card nativo do link do portal.
        - reply_text: se informado, publica imediatamente uma resposta (thread) com o link/CTA.
        """
        headers, auth = self._build_request_auth()

        media_id: Optional[str] = None
        media_attached = 'none'
        media_warning: Optional[str] = None

        if media_mode == 'video' and media_path and Path(media_path).exists():
            try:
                media_id = self.upload_media(Path(media_path), media_category='tweet_video')
                media_attached = 'video'
            except Exception as vid_err:
                media_warning = str(vid_err)
                logger.warning("⚠️ Upload de vídeo no X.com falhou (%s). Tentando fallback para imagem/texto...", vid_err)
                if fallback_image_path and Path(fallback_image_path).exists():
                    try:
                        media_id = self.upload_media(Path(fallback_image_path), media_category='tweet_image')
                        media_attached = 'image_fallback'
                    except Exception as img_err:
                        media_warning = f"video={vid_err} | image={img_err}"
                        logger.warning("⚠️ Upload de imagem no X.com também falhou (%s). Publicando texto com link.", img_err)
        elif media_mode == 'image':
            img_candidate = fallback_image_path or media_path
            if img_candidate and Path(img_candidate).exists():
                try:
                    media_id = self.upload_media(Path(img_candidate), media_category='tweet_image')
                    media_attached = 'image'
                except Exception as img_err:
                    media_warning = str(img_err)
                    logger.warning("⚠️ Upload de imagem no X.com falhou (%s). Publicando texto com link.", img_err)

        payload: Dict[str, Any] = {'text': text.strip()}
        if media_id:
            payload['media'] = {'media_ids': [media_id]}

        logger.info("📤 Publicando post no X.com (media=%s)...", media_attached)
        res = requests.post(
            f"{X_API_BASE}/tweets",
            headers={**headers, 'Content-Type': 'application/json'},
            auth=auth,
            json=payload,
            timeout=30,
        )
        if not res.ok:
            raise RuntimeError(f"Erro ao publicar no X.com ({res.status_code}): {res.text}")

        tweet_data = res.json().get('data') or {}
        tweet_id = str(tweet_data.get('id') or '')
        if not tweet_id:
            raise RuntimeError(f"X.com não retornou ID do post: {res.text}")

        # Resolve username caso ainda não salvo para montar URL pública correta
        handle = self.username
        if not handle:
            try:
                me = self.get_me()
                handle = me.get('username') or 'umfuturoproximo'
            except Exception:
                handle = 'umfuturoproximo'

        post_url = f"https://x.com/{handle}/status/{tweet_id}"

        reply_tweet_id = None
        reply_error = None
        if (reply_text or '').strip():
            try:
                r_res = requests.post(
                    f"{X_API_BASE}/tweets",
                    headers={**headers, 'Content-Type': 'application/json'},
                    auth=auth,
                    json={
                        'text': reply_text.strip(),
                        'reply': {'in_reply_to_tweet_id': tweet_id},
                    },
                    timeout=30,
                )
                if r_res.ok:
                    reply_tweet_id = str((r_res.json().get('data') or {}).get('id') or '')
                    logger.info("💬 Resposta com link publicada na thread do X.com (reply_id=%s).", reply_tweet_id)
                else:
                    reply_error = f"HTTP {r_res.status_code}: {r_res.text}"
                    logger.warning("⚠️ Falha ao publicar resposta com link no X.com: %s", reply_error)
            except Exception as re_err:
                reply_error = str(re_err)
                logger.warning("⚠️ Erro ao publicar resposta no X.com: %s", re_err)

        logger.info("✅ Publicado no X.com! URL: %s", post_url)
        return {
            'tweet_id': tweet_id,
            'username': handle,
            'url': post_url,
            'media_attached': media_attached,
            'media_warning': media_warning,
            'reply_tweet_id': reply_tweet_id,
            'reply_error': reply_error,
        }
