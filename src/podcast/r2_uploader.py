"""
Cliente de Upload para Cloudflare R2 (Zero dependências externas além de requests).

Suporta 2 modos de autenticação:
1. API S3-compatível do Cloudflare R2 (AWS Signature Version 4 pura em Python stdlib):
   - Chaves permanentes R2 (`access_key_id` + `secret_access_key`)
   - Credenciais temporárias STS R2 (`access_key_id` + `secret_access_key` + `session_token`)
2. Cloudflare REST API v4 (`cf_api_token` com permissão Workers R2 Storage Write).

Os arquivos públicos ficam servidos gratuitamente com zero custo de banda (egress $0) e suporte nativo
a HTTP 206 Byte-Range (exigido pelo Apple Podcasts, Spotify e player HTML5).
"""

import datetime
import hashlib
import hmac
import json
import logging
import mimetypes
import os
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote
import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
R2_CREDS_FILE = BASE_DIR / 'data' / 'r2_credentials.json'

DEFAULT_ACCOUNT_ID = '294a4e9ad537ed670e659755b9dceded'
DEFAULT_BUCKET_NAME = 'umfuturoproximo'
DEFAULT_PUBLIC_BASE_URL = 'https://pub-4219b2ba35ca4d578673955bfefb4d70.r2.dev'


def load_r2_credentials() -> Dict[str, Any]:
    creds: Dict[str, Any] = {
        'account_id': os.environ.get('CF_ACCOUNT_ID', DEFAULT_ACCOUNT_ID),
        'bucket_name': os.environ.get('R2_BUCKET_NAME', DEFAULT_BUCKET_NAME),
        'public_base_url': os.environ.get('NEXT_PUBLIC_R2_PUBLIC_URL', DEFAULT_PUBLIC_BASE_URL),
        'access_key_id': os.environ.get('R2_ACCESS_KEY_ID', ''),
        'secret_access_key': os.environ.get('R2_SECRET_ACCESS_KEY', ''),
        'session_token': os.environ.get('R2_SESSION_TOKEN', ''),
        'cf_api_token': os.environ.get('CF_API_TOKEN', ''),
    }
    if R2_CREDS_FILE.exists():
        try:
            saved = json.loads(R2_CREDS_FILE.read_text(encoding='utf-8'))
            for k, v in saved.items():
                if v:
                    creds[k] = v
        except Exception as e:
            logger.warning("Não foi possível ler %s: %s", R2_CREDS_FILE, e)
    creds['public_base_url'] = str(creds.get('public_base_url') or DEFAULT_PUBLIC_BASE_URL).rstrip('/')
    return creds


def save_r2_credentials(updates: Dict[str, Any]) -> Path:
    current = load_r2_credentials()
    for k, v in updates.items():
        if v is not None:
            current[k] = v
    R2_CREDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    R2_CREDS_FILE.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding='utf-8')
    return R2_CREDS_FILE


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode('utf-8'), hashlib.sha256).digest()


def _get_signature_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _sign(('AWS4' + secret_key).encode('utf-8'), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, 'aws4_request')


class CloudflareR2Uploader:
    """Faz upload direto de MP3s e capas para o bucket Cloudflare R2 com metadados HTTP corretos."""

    def __init__(self, creds: Optional[Dict[str, Any]] = None):
        self.creds = creds or load_r2_credentials()
        self.account_id = self.creds.get('account_id') or DEFAULT_ACCOUNT_ID
        self.bucket_name = self.creds.get('bucket_name') or DEFAULT_BUCKET_NAME
        self.public_base_url = (self.creds.get('public_base_url') or DEFAULT_PUBLIC_BASE_URL).rstrip('/')

    def is_configured(self) -> bool:
        has_s3 = bool(self.creds.get('access_key_id') and self.creds.get('secret_access_key'))
        has_cf = bool(self.creds.get('cf_api_token'))
        return has_s3 or has_cf

    def public_url_for(self, object_key: str) -> str:
        clean_key = object_key.lstrip('/')
        return f"{self.public_base_url}/{clean_key}"

    def upload_file(
        self,
        local_path: Path,
        object_key: str,
        content_type: Optional[str] = None,
        cache_control: str = 'public, max-age=31536000',
    ) -> Dict[str, Any]:
        local_path = Path(local_path).resolve()
        if not local_path.exists():
            raise FileNotFoundError(f"Arquivo local não encontrado para upload R2: {local_path}")

        clean_key = object_key.lstrip('/').replace('\\', '/')
        if not content_type:
            if clean_key.lower().endswith('.mp3'):
                content_type = 'audio/mpeg'
            elif clean_key.lower().endswith(('.jpg', '.jpeg')):
                content_type = 'image/jpeg'
            elif clean_key.lower().endswith('.png'):
                content_type = 'image/png'
            else:
                content_type = mimetypes.guess_type(clean_key)[0] or 'application/octet-stream'

        payload = local_path.read_bytes()
        size_bytes = len(payload)

        if self.creds.get('access_key_id') and self.creds.get('secret_access_key'):
            self._put_via_s3_sigv4(
                object_key=clean_key,
                payload=payload,
                content_type=content_type,
                cache_control=cache_control,
            )
            via = 'r2_s3_sigv4'
        elif self.creds.get('cf_api_token'):
            self._put_via_cf_api(
                object_key=clean_key,
                payload=payload,
                content_type=content_type,
            )
            via = 'cf_rest_api'
        else:
            raise RuntimeError(
                "Credenciais de escrita do Cloudflare R2 não configuradas. "
                "Configure com: python main_podcast.py set-r2 --access-key <ID> --secret-key <SECRET>"
            )

        pub_url = self.public_url_for(clean_key)
        logger.info("☁️ Upload R2 concluído (%s): %s (%d KB)", via, pub_url, size_bytes // 1024)
        return {
            'ok': True,
            'via': via,
            'bucket': self.bucket_name,
            'key': clean_key,
            'bytes': size_bytes,
            'content_type': content_type,
            'url': pub_url,
        }

    def _put_via_s3_sigv4(
        self,
        object_key: str,
        payload: bytes,
        content_type: str,
        cache_control: str,
    ) -> None:
        access_key = str(self.creds['access_key_id']).strip()
        secret_key = str(self.creds['secret_access_key']).strip()
        session_token = str(self.creds.get('session_token') or '').strip()

        region = 'auto'
        service = 's3'
        host = f"{self.account_id}.r2.cloudflarestorage.com"
        encoded_key = '/'.join(quote(part, safe='-_.~') for part in object_key.split('/'))
        canonical_uri = f"/{self.bucket_name}/{encoded_key}"
        endpoint = f"https://{host}{canonical_uri}"

        now = datetime.datetime.now(datetime.timezone.utc)
        amz_date = now.strftime('%Y%m%dT%H%M%SZ')
        date_stamp = now.strftime('%Y%m%d')
        payload_hash = hashlib.sha256(payload).hexdigest()

        headers_to_sign = {
            'cache-control': cache_control,
            'content-type': content_type,
            'host': host,
            'x-amz-content-sha256': payload_hash,
            'x-amz-date': amz_date,
        }
        if session_token:
            headers_to_sign['x-amz-security-token'] = session_token

        sorted_keys = sorted(headers_to_sign.keys())
        canonical_headers = ''.join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_keys)
        signed_headers = ';'.join(sorted_keys)

        canonical_request = '\n'.join([
            'PUT',
            canonical_uri,
            '',
            canonical_headers,
            signed_headers,
            payload_hash,
        ])

        algorithm = 'AWS4-HMAC-SHA256'
        credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
        string_to_sign = '\n'.join([
            algorithm,
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode('utf-8')).hexdigest(),
        ])

        signing_key = _get_signature_key(secret_key, date_stamp, region, service)
        signature = hmac.new(signing_key, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()

        auth_header = (
            f"{algorithm} Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        req_headers = {
            'Authorization': auth_header,
            'Cache-Control': cache_control,
            'Content-Type': content_type,
            'x-amz-content-sha256': payload_hash,
            'x-amz-date': amz_date,
        }
        if session_token:
            req_headers['x-amz-security-token'] = session_token

        resp = requests.put(endpoint, data=payload, headers=req_headers, timeout=180)
        if resp.status_code not in (200, 201, 204):
            raise RuntimeError(
                f"Falha no upload S3 R2 ({resp.status_code}) para {object_key}: {resp.text[:500]}"
            )

    def _put_via_cf_api(self, object_key: str, payload: bytes, content_type: str) -> None:
        token = str(self.creds['cf_api_token']).strip()
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}"
            f"/r2/buckets/{self.bucket_name}/objects/{object_key}"
        )
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': content_type,
        }
        resp = requests.put(url, data=payload, headers=headers, timeout=180)
        if not resp.ok:
            raise RuntimeError(
                f"Falha no upload Cloudflare API R2 ({resp.status_code}) para {object_key}: {resp.text[:500]}"
            )
