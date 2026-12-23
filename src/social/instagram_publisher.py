"""
Publicador Oficial Instagram Graph API v22.0 (@umfuturoproximonews).

Suporta automaticamente as duas arquiteturas oficiais da Meta:
1. Instagram API with Instagram Login (tokens 'IGA...', host graph.instagram.com) — Não exige Página do Facebook!
2. Instagram API with Facebook Login (tokens 'EAA...', host graph.facebook.com) — Vinculado a Página do Facebook.

Publica:
- Reels 9:16 (media_type=REELS, share_to_feed=true, cover_url)
- Imagem única 4:5
- Carrossel de até 10 slides (media_type=CAROUSEL)
"""

import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger(__name__)

API_VERSION = 'v22.0'


class InstagramPublisher:
    """Cliente oficial de publicação de Reels, Imagens e Carrosséis na Meta Graph API."""

    def __init__(
        self,
        access_token: str,
        ig_user_id: str = '',
        graph_host: str = 'auto',
    ):
        self.access_token = (access_token or '').strip()
        self.ig_user_id = (ig_user_id or '').strip()
        if graph_host == 'auto':
            if self.access_token.startswith('IGA'):
                self.base_url = f"https://graph.instagram.com/{API_VERSION}"
            else:
                self.base_url = f"https://graph.facebook.com/{API_VERSION}"
        else:
            self.base_url = f"https://{graph_host.rstrip('/')}/{API_VERSION}"

    def is_configured(self) -> bool:
        return bool(self.access_token)

    def resolve_account_info(self) -> Dict[str, Any]:
        """Descobre e valida o ig_user_id e username (@umfuturoproximonews) associados ao token."""
        if not self.access_token:
            raise ValueError("Access token do Instagram não configurado.")

        # 1. Fluxo Instagram Login (graph.instagram.com/me)
        if 'graph.instagram.com' in self.base_url:
            res = requests.get(
                f"{self.base_url}/me",
                params={
                    'fields': 'user_id,id,username,name,account_type,media_count',
                    'access_token': self.access_token,
                },
                timeout=15,
            )
            res.raise_for_status()
            data = res.json()
            # Na API com Instagram Login, 'user_id' é o ID profissional usado nos endpoints /{ig-user-id}/media
            resolved_id = str(data.get('user_id') or data.get('id') or '')
            if resolved_id and not self.ig_user_id:
                self.ig_user_id = resolved_id
            return {
                'ig_user_id': self.ig_user_id or resolved_id,
                'username': data.get('username', ''),
                'name': data.get('name', ''),
                'account_type': data.get('account_type', ''),
                'graph_base': self.base_url,
            }

        # 2. Fluxo Facebook Login (graph.facebook.com)
        if self.ig_user_id:
            res = requests.get(
                f"{self.base_url}/{self.ig_user_id}",
                params={
                    'fields': 'id,username,name,followers_count,media_count',
                    'access_token': self.access_token,
                },
                timeout=15,
            )
            res.raise_for_status()
            data = res.json()
            return {
                'ig_user_id': data.get('id', self.ig_user_id),
                'username': data.get('username', ''),
                'name': data.get('name', ''),
                'followers_count': data.get('followers_count'),
                'graph_base': self.base_url,
            }

        # Auto-descobre a partir das Páginas do Facebook vinculadas
        pages_res = requests.get(
            f"{self.base_url}/me/accounts",
            params={
                'fields': 'id,name,instagram_business_account{id,username,name}',
                'access_token': self.access_token,
            },
            timeout=15,
        )
        pages_res.raise_for_status()
        for page in pages_res.json().get('data', []):
            ig_acc = page.get('instagram_business_account')
            if ig_acc and ig_acc.get('id'):
                self.ig_user_id = str(ig_acc['id'])
                return {
                    'ig_user_id': self.ig_user_id,
                    'username': ig_acc.get('username', ''),
                    'name': ig_acc.get('name', ''),
                    'facebook_page': page.get('name', ''),
                    'graph_base': self.base_url,
                }

        raise RuntimeError(
            "Nenhuma conta profissional do Instagram vinculada foi encontrada para este token Facebook. "
            "Verifique se @umfuturoproximonews é conta Comercial/Criador vinculada à Página ou use token Instagram Login (IGA...)."
        )

    def publish_reel(
        self,
        video_url: str,
        caption: str,
        cover_url: Optional[str] = None,
        share_to_feed: bool = True,
        poll_interval: int = 5,
        max_wait_seconds: int = 180,
    ) -> Dict[str, Any]:
        """Cria o container REELS, aguarda processamento pela Meta e publica no perfil."""
        if not self.ig_user_id:
            self.resolve_account_info()

        payload = {
            'media_type': 'REELS',
            'video_url': video_url,
            'caption': caption[:2200],
            'share_to_feed': 'true' if share_to_feed else 'false',
            'access_token': self.access_token,
        }
        if cover_url:
            payload['cover_url'] = cover_url

        logger.info("📤 Criando container de Reel no Instagram (ig_user_id=%s)...", self.ig_user_id)
        init_res = requests.post(f"{self.base_url}/{self.ig_user_id}/media", data=payload, timeout=30)
        if not init_res.ok:
            raise RuntimeError(f"Erro ao criar container Reel ({init_res.status_code}): {init_res.text}")

        container_id = init_res.json().get('id')
        if not container_id:
            raise RuntimeError(f"Resposta sem container ID: {init_res.text}")

        self._wait_for_container(container_id, poll_interval=poll_interval, max_wait_seconds=max_wait_seconds)
        return self._publish_container(container_id)

    def publish_reel_file(
        self,
        video_path: Path,
        caption: str,
        cover_url: Optional[str] = None,
        share_to_feed: bool = True,
        poll_interval: int = 5,
        max_wait_seconds: int = 180,
    ) -> Dict[str, Any]:
        """
        Publica um Reel enviando os bytes do MP4 diretamente para os servidores da Meta
        via Resumable Upload API (rupload.facebook.com/ig-api-upload), sem depender de URL externa.
        """
        if not self.ig_user_id:
            self.resolve_account_info()

        video_path = Path(video_path).resolve()
        if not video_path.exists():
            raise FileNotFoundError(f"Arquivo de vídeo não encontrado: {video_path}")
        file_size = video_path.stat().st_size

        payload = {
            'media_type': 'REELS',
            'upload_type': 'resumable',
            'caption': caption[:2200],
            'share_to_feed': 'true' if share_to_feed else 'false',
            'access_token': self.access_token,
        }
        if cover_url:
            payload['cover_url'] = cover_url

        logger.info("📤 Iniciando container Resumable Upload de Reel (ig_user_id=%s, %d KB)...", self.ig_user_id, file_size // 1024)
        init_res = requests.post(f"{self.base_url}/{self.ig_user_id}/media", data=payload, timeout=30)
        if not init_res.ok:
            raise RuntimeError(f"Erro ao iniciar container resumable ({init_res.status_code}): {init_res.text}")

        init_data = init_res.json()
        container_id = init_data.get('id')
        upload_uri = init_data.get('uri') or f"https://rupload.facebook.com/ig-api-upload/{API_VERSION}/{container_id}"
        if not container_id:
            raise RuntimeError(f"Resposta sem container ID: {init_res.text}")

        logger.info("⬆️ Enviando MP4 binário diretamente para Meta (%s)...", upload_uri)
        with open(video_path, 'rb') as vf:
            up_res = requests.post(
                upload_uri,
                headers={
                    'Authorization': f'OAuth {self.access_token}',
                    'offset': '0',
                    'file_size': str(file_size),
                    'Content-Type': 'application/octet-stream',
                },
                data=vf,
                timeout=180,
            )
        if not up_res.ok:
            raise RuntimeError(f"Erro no upload binário rupload ({up_res.status_code}): {up_res.text}")

        self._wait_for_container(container_id, poll_interval=poll_interval, max_wait_seconds=max_wait_seconds)
        return self._publish_container(container_id)

    def publish_carousel(
        self,
        image_urls: List[str],
        caption: str,
    ) -> Dict[str, Any]:
        """Publica um carrossel de imagens 4:5 (ou post único se apenas 1 imagem)."""
        if not self.ig_user_id:
            self.resolve_account_info()

        if len(image_urls) == 1:
            init_res = requests.post(
                f"{self.base_url}/{self.ig_user_id}/media",
                data={
                    'image_url': image_urls[0],
                    'caption': caption[:2200],
                    'access_token': self.access_token,
                },
                timeout=30,
            )
            if not init_res.ok:
                raise RuntimeError(f"Erro ao criar post de imagem ({init_res.status_code}): {init_res.text}")
            cid = init_res.json()['id']
            self._wait_for_container(cid, poll_interval=3, max_wait_seconds=60)
            return self._publish_container(cid)

        child_ids: List[str] = []
        for url in image_urls[:10]:
            r = requests.post(
                f"{self.base_url}/{self.ig_user_id}/media",
                data={
                    'image_url': url,
                    'is_carousel_item': 'true',
                    'access_token': self.access_token,
                },
                timeout=30,
            )
            if not r.ok:
                raise RuntimeError(f"Erro ao criar item do carrossel ({r.status_code}): {r.text}")
            cid = r.json()['id']
            self._wait_for_container(cid, poll_interval=2, max_wait_seconds=45)
            child_ids.append(cid)

        parent_res = requests.post(
            f"{self.base_url}/{self.ig_user_id}/media",
            data={
                'media_type': 'CAROUSEL',
                'children': ','.join(child_ids),
                'caption': caption[:2200],
                'access_token': self.access_token,
            },
            timeout=30,
        )
        if not parent_res.ok:
            raise RuntimeError(f"Erro ao criar container CAROUSEL ({parent_res.status_code}): {parent_res.text}")
        parent_id = parent_res.json()['id']
        self._wait_for_container(parent_id, poll_interval=3, max_wait_seconds=60)
        return self._publish_container(parent_id)

    def _wait_for_container(self, container_id: str, poll_interval: int = 5, max_wait_seconds: int = 180):
        deadline = time.time() + max_wait_seconds
        while time.time() < deadline:
            r = requests.get(
                f"{self.base_url}/{container_id}",
                params={
                    'fields': 'status_code,status',
                    'access_token': self.access_token,
                },
                timeout=15,
            )
            if r.ok:
                data = r.json()
                code = (data.get('status_code') or '').upper()
                if code in ('FINISHED', 'PUBLISHED', ''):
                    if code == 'FINISHED' or not code:
                        return
                elif code in ('ERROR', 'EXPIRED'):
                    raise RuntimeError(f"Processamento de mídia rejeitado pela Meta ({code}): {data}")
                logger.info("⏳ Processando mídia na Meta (container=%s, status=%s)...", container_id, code)
            time.sleep(poll_interval)
        raise TimeoutError(f"Timeout aguardando processamento do container Instagram {container_id}")

    def _publish_container(self, container_id: str) -> Dict[str, Any]:
        pub_res = requests.post(
            f"{self.base_url}/{self.ig_user_id}/media_publish",
            data={
                'creation_id': container_id,
                'access_token': self.access_token,
            },
            timeout=30,
        )
        if not pub_res.ok:
            raise RuntimeError(f"Erro em media_publish ({pub_res.status_code}): {pub_res.text}")

        media_id = pub_res.json().get('id')
        permalink = ''
        if media_id:
            try:
                p_res = requests.get(
                    f"{self.base_url}/{media_id}",
                    params={'fields': 'id,permalink,shortcode', 'access_token': self.access_token},
                    timeout=15,
                )
                if p_res.ok:
                    permalink = p_res.json().get('permalink', '')
            except Exception:
                pass

        logger.info("✅ Publicado no Instagram com sucesso! Media ID: %s | URL: %s", media_id, permalink)
        return {
            'media_id': media_id,
            'permalink': permalink or f"ig_media:{media_id}",
            'container_id': container_id,
        }

    def refresh_long_lived_token(self) -> Optional[Dict[str, Any]]:
        """Renova token de longa duração (60 dias) da API Instagram Login."""
        if 'graph.instagram.com' not in self.base_url:
            return None
        r = requests.get(
            'https://graph.instagram.com/refresh_access_token',
            params={
                'grant_type': 'ig_refresh_token',
                'access_token': self.access_token,
            },
            timeout=15,
        )
        if r.ok:
            return r.json()
        return None
