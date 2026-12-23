"""
Hospedador temporário HTTPS de mídia para ingestão da Meta (Instagram Graph API).

A API oficial do Instagram exige que vídeos (video_url) e imagens (image_url / cover_url)
estejam acessíveis em uma URL HTTPS pública durante os ~15-45 segundos em que os servidores
da Meta baixam o arquivo para criar o container.

Suporta 3 provedores em cascata automática:
1. Supabase Storage (bucket público 'social-media' no próprio projeto Supabase, se service_role_key configurada)
2. Túnel HTTPS local via Ngrok (se ngrok autenticado na máquina)
3. Staging HTTPS efêmero de 1 hora (Litterbox / Tmpfiles) — zero configuração necessária!
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import logging
import mimetypes
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Optional
import requests

logger = logging.getLogger(__name__)


class QuietHTTPHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class PublicMediaHoster:
    """Gerencia URLs HTTPS públicas temporárias ou permanentes para upload na Graph API."""

    def __init__(
        self,
        supabase_url: str = '',
        supabase_service_key: str = '',
        supabase_bucket: str = 'social-media',
        preferred_provider: str = 'auto',
    ):
        self.supabase_url = (supabase_url or '').rstrip('/')
        self.supabase_service_key = (supabase_service_key or '').strip()
        self.supabase_bucket = supabase_bucket
        self.preferred_provider = preferred_provider
        self._http_server: Optional[ThreadingHTTPServer] = None
        self._ngrok_proc: Optional[subprocess.Popen] = None
        self._ngrok_base_url: Optional[str] = None
        self._served_dir: Optional[Path] = None

    def publish_file(self, file_path: Path) -> str:
        """Retorna uma URL HTTPS pública direta para o arquivo local informado."""
        file_path = Path(file_path).resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Arquivo de mídia não encontrado: {file_path}")

        providers = []
        if self.preferred_provider == 'supabase':
            providers = ['supabase', 'ephemeral', 'ngrok']
        elif self.preferred_provider == 'ngrok':
            providers = ['ngrok', 'supabase', 'ephemeral']
        elif self.preferred_provider == 'ephemeral':
            providers = ['ephemeral', 'supabase', 'ngrok']
        else:
            if self.supabase_url and self.supabase_service_key:
                providers.append('supabase')
            providers.extend(['ephemeral', 'ngrok'])

        last_err = None
        for prov in providers:
            try:
                if prov == 'supabase' and self.supabase_url and self.supabase_service_key:
                    url = self._upload_supabase(file_path)
                    if url:
                        return url
                elif prov == 'ngrok':
                    url = self._serve_via_ngrok(file_path)
                    if url:
                        return url
                elif prov == 'ephemeral':
                    url = self._upload_ephemeral(file_path)
                    if url:
                        return url
            except Exception as e:
                last_err = e
                logger.warning("Provedor de staging HTTPS '%s' indisponível: %s", prov, e)

        raise RuntimeError(
            f"Não foi possível gerar URL HTTPS pública para {file_path.name}. Último erro: {last_err}"
        )

    def _upload_supabase(self, file_path: Path) -> Optional[str]:
        headers_json = {
            'apikey': self.supabase_service_key,
            'Authorization': f'Bearer {self.supabase_service_key}',
            'Content-Type': 'application/json',
        }
        # Garante que o bucket público exista
        b_res = requests.get(
            f"{self.supabase_url}/storage/v1/bucket/{self.supabase_bucket}",
            headers=headers_json,
            timeout=10,
        )
        if b_res.status_code == 404 or 'not found' in b_res.text.lower():
            create_res = requests.post(
                f"{self.supabase_url}/storage/v1/bucket",
                headers=headers_json,
                json={'id': self.supabase_bucket, 'name': self.supabase_bucket, 'public': True},
                timeout=10,
            )
            create_res.raise_for_status()

        mime = mimetypes.guess_type(str(file_path))[0] or 'application/octet-stream'
        obj_key = f"{time.strftime('%Y%m%d')}/{uuid.uuid4().hex[:8]}_{file_path.name}"
        up_headers = {
            'apikey': self.supabase_service_key,
            'Authorization': f'Bearer {self.supabase_service_key}',
            'Content-Type': mime,
            'x-upsert': 'true',
        }
        with open(file_path, 'rb') as f:
            up_res = requests.post(
                f"{self.supabase_url}/storage/v1/object/{self.supabase_bucket}/{obj_key}",
                headers=up_headers,
                data=f,
                timeout=120,
            )
        up_res.raise_for_status()
        pub_url = f"{self.supabase_url}/storage/v1/object/public/{self.supabase_bucket}/{obj_key}"
        logger.info("☁️ Mídia hospedada no Supabase Storage: %s", pub_url)
        return pub_url

    def _upload_ephemeral(self, file_path: Path) -> Optional[str]:
        """Faz upload temporário (expiração automática 1h) para ingestão imediata pela Meta."""
        mime = mimetypes.guess_type(str(file_path))[0] or 'application/octet-stream'

        # Tentativa 1: Litterbox (expiração automática 1h, retorna URL HTTPS raw direta com extensão .mp4/.jpg)
        try:
            with open(file_path, 'rb') as f:
                resp = requests.post(
                    'https://litterbox.catbox.moe/resources/internals/api.php',
                    data={'reqtype': 'fileupload', 'time': '1h'},
                    files={'fileToUpload': (file_path.name, f, mime)},
                    timeout=90,
                )
            if resp.status_code == 200 and resp.text.strip().startswith('https://'):
                url = resp.text.strip()
                logger.info("☁️ Mídia em staging HTTPS temporário (1h): %s", url)
                return url
        except Exception as e:
            logger.debug("Litterbox indisponível: %s", e)

        # Tentativa 2: tmpfiles.org (converte URL para link raw /dl/)
        try:
            with open(file_path, 'rb') as f:
                resp = requests.post(
                    'https://tmpfiles.org/api/v1/upload',
                    files={'file': (file_path.name, f, mime)},
                    timeout=90,
                )
            if resp.status_code == 200:
                raw_url = (resp.json().get('data') or {}).get('url', '')
                if raw_url:
                    direct_url = raw_url.replace('http://', 'https://').replace('tmpfiles.org/', 'tmpfiles.org/dl/', 1)
                    logger.info("☁️ Mídia em staging HTTPS temporário (tmpfiles): %s", direct_url)
                    return direct_url
        except Exception as e:
            logger.debug("Tmpfiles indisponível: %s", e)

        return None

    def _serve_via_ngrok(self, file_path: Path) -> Optional[str]:
        root_dir = file_path.parent.parent
        if not self._ngrok_base_url or self._served_dir != root_dir:
            self.close()
            handler = partial(QuietHTTPHandler, directory=str(root_dir))
            self._http_server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
            port = self._http_server.server_address[1]
            t = threading.Thread(target=self._http_server.serve_forever, daemon=True)
            t.start()

            self._ngrok_proc = subprocess.Popen(
                ['ngrok', 'http', str(port), '--log=stdout'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            pub_base = None
            for _ in range(16):
                time.sleep(0.5)
                try:
                    tun = requests.get('http://127.0.0.1:4040/api/tunnels', timeout=2).json()
                    for item in tun.get('tunnels', []):
                        purl = item.get('public_url', '')
                        if purl.startswith('https://'):
                            pub_base = purl.rstrip('/')
                            break
                    if pub_base:
                        break
                except Exception:
                    continue
            if not pub_base:
                self.close()
                raise RuntimeError("Ngrok não abriu túnel HTTPS (verifique 'ngrok config add-authtoken').")
            self._ngrok_base_url = pub_base
            self._served_dir = root_dir

        rel = file_path.relative_to(self._served_dir).as_posix()
        url = f"{self._ngrok_base_url}/{rel}"
        logger.info("☁️ Mídia servida via túnel Ngrok HTTPS: %s", url)
        return url

    def close(self):
        if self._ngrok_proc:
            try:
                self._ngrok_proc.terminate()
            except Exception:
                pass
            self._ngrok_proc = None
        if self._http_server:
            try:
                self._http_server.shutdown()
                self._http_server.server_close()
            except Exception:
                pass
            self._http_server = None
        self._ngrok_base_url = None
