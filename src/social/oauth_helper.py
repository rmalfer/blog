"""
Assistente OAuth 2.0 + Gerenciador de Credenciais Sociais (data/social_tokens.json).

Suporta:
1. Servidor local de callback HTTP (http://127.0.0.1:9876/callback/) para:
   - TikTok Login Kit v2 com PKCE (S256 hex)
   - X.com API v2 OAuth 2.0 com PKCE (RFC 7636 S256 base64url + offline.access + media.write)
   - Instagram Business Login / Facebook Login OAuth2
2. Salvamento direto de tokens/chaves (Instagram IGA..., TikTok, X.com OAuth 1.0a ou OAuth 2.0).
"""

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import logging
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlencode, urlparse
import webbrowser
import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
TOKENS_FILE = BASE_DIR / 'data' / 'social_tokens.json'
DEFAULT_REDIRECT_URI = 'http://127.0.0.1:9876/callback/'


def load_social_tokens() -> Dict[str, Any]:
    if not TOKENS_FILE.exists():
        return {'instagram': {}, 'tiktok': {}, 'youtube': {}, 'x': {}}
    try:
        data = json.loads(TOKENS_FILE.read_text(encoding='utf-8'))
        data.setdefault('instagram', {})
        data.setdefault('tiktok', {})
        data.setdefault('youtube', {})
        data.setdefault('x', {})
        return data
    except Exception as e:
        logger.warning("Erro ao ler %s: %s", TOKENS_FILE, e)
        return {'instagram': {}, 'tiktok': {}, 'youtube': {}, 'x': {}}


def save_social_tokens(tokens: Dict[str, Any]) -> None:
    TOKENS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKENS_FILE.write_text(json.dumps(tokens, ensure_ascii=False, indent=2), encoding='utf-8')


def update_platform_tokens(platform: str, new_values: Dict[str, Any]) -> Dict[str, Any]:
    tokens = load_social_tokens()
    curr = tokens.get(platform, {})
    curr.update(new_values)
    curr['updated_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    tokens[platform] = curr
    save_social_tokens(tokens)
    return curr


def generate_pkce_pair() -> tuple[str, str]:
    """Gera code_verifier e code_challenge (SHA-256 hex exigido pelo TikTok Login Kit Desktop)."""
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~'
    verifier = ''.join(secrets.choice(alphabet) for _ in range(64))
    challenge = hashlib.sha256(verifier.encode('ascii')).hexdigest()
    return verifier, challenge


def generate_rfc7636_pkce_pair() -> tuple[str, str]:
    """Gera code_verifier e code_challenge padrão RFC 7636 (SHA-256 base64url sem padding, exigido pelo X.com)."""
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~'
    verifier = ''.join(secrets.choice(alphabet) for _ in range(64))
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return verifier, challenge


def _capture_oauth_code_localhost(port: int = 8765, timeout_sec: int = 300) -> Dict[str, str]:
    """Escuta o redirecionamento http://localhost:8765/callback/?code=... no navegador."""
    captured: Dict[str, str] = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            for k, v in params.items():
                if v:
                    captured[k] = v[0]

            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            ok = 'code' in captured
            title = "Autorização Concluída!" if ok else "Erro na Autorização"
            detail = (
                "Código OAuth recebido com sucesso pelo script Python do portal Um Futuro Próximo. "
                "Você já pode voltar ao terminal."
                if ok else f"Detalhes: {captured}"
            )
            html = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{background:#0A0A0A;color:#fff;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
.box{{max-width:480px;padding:32px;border-radius:16px;border:2px solid #00D66C;background:#141615;text-align:center}}
h1{{color:#00D66C;margin-top:0}}</style></head>
<body><div class="box"><h1>{title}</h1><p>{detail}</p></div></body></html>"""
            self.wfile.write(html.encode('utf-8'))

        def log_message(self, format, *args):
            pass

    server = HTTPServer(('127.0.0.1', port), CallbackHandler)
    server.timeout = timeout_sec
    server.handle_request()
    server.server_close()
    return captured


def run_tiktok_oauth_flow(
    client_key: str,
    client_secret: str,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    scopes: str = 'user.info.basic,video.upload,video.publish',
    open_browser: bool = True,
) -> Dict[str, Any]:
    """Executa o fluxo OAuth 2.0 + PKCE completo do TikTok Login Kit v2."""
    state = secrets.token_hex(12)
    verifier, challenge = generate_pkce_pair()

    params = {
        'client_key': client_key,
        'response_type': 'code',
        'scope': scopes,
        'redirect_uri': redirect_uri,
        'state': state,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
    }
    auth_url = f"https://www.tiktok.com/v2/auth/authorize/?{urlencode(params)}"
    print("\n🔗 URL de Autorização do TikTok (@umfuturoproximonews):", flush=True)
    print(f"   {auth_url}\n", flush=True)

    if open_browser:
        webbrowser.open(auth_url)

    parsed_redir = urlparse(redirect_uri)
    port = parsed_redir.port or 8765
    print(f"⏳ Aguardando autorização no navegador (escutando em http://localhost:{port}/callback/)...", flush=True)
    result = _capture_oauth_code_localhost(port=port)

    if 'code' not in result:
        raise RuntimeError(f"Autorização TikTok não retornou código: {result}")

    token_res = requests.post(
        'https://open.tiktokapis.com/v2/oauth/token/',
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        data={
            'client_key': client_key,
            'client_secret': client_secret,
            'code': result['code'],
            'grant_type': 'authorization_code',
            'redirect_uri': redirect_uri,
            'code_verifier': verifier,
        },
        timeout=25,
    )
    token_res.raise_for_status()
    tok = token_res.json()
    if 'access_token' not in tok:
        raise RuntimeError(f"Erro ao trocar código por token no TikTok: {tok}")

    saved = update_platform_tokens('tiktok', {
        'client_key': client_key,
        'client_secret': client_secret,
        'access_token': tok['access_token'],
        'refresh_token': tok.get('refresh_token', ''),
        'open_id': tok.get('open_id', ''),
        'scope': tok.get('scope', ''),
        'expires_at': time.time() + float(tok.get('expires_in', 86400)),
    })
    return saved


def run_instagram_oauth_flow(
    app_id: str,
    app_secret: str,
    redirect_uri: str = 'https://umfuturoproximo.com.br/auth/social-callback',
    manual_code: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Troca código OAuth do Instagram Business Login por Long-Lived Token (60 dias).
    Nota: para uso próprio, você também pode gerar o token em 1 clique direto no painel
    Meta for Developers (Instagram -> API setup with Instagram login -> Generate access token)
    e salvar com: python main_social.py set-token --platform instagram --token IGA...
    """
    scopes = 'instagram_business_basic,instagram_business_content_publish'
    auth_url = (
        "https://www.instagram.com/oauth/authorize?"
        + urlencode({
            'enable_fb_login': '0',
            'force_authentication': '1',
            'client_id': app_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'scope': scopes,
        })
    )
    if not manual_code:
        print("\n🔗 Abra esta URL no navegador para autorizar @umfuturoproximonews no Instagram:")
        print(f"   {auth_url}\n")
        webbrowser.open(auth_url)
        manual_code = input("Cole aqui o 'code' exibido na página de callback após autorizar: ").strip()
        manual_code = manual_code.split('#_')[0].strip()

    short_res = requests.post(
        'https://api.instagram.com/oauth/access_token',
        data={
            'client_id': app_id,
            'client_secret': app_secret,
            'grant_type': 'authorization_code',
            'redirect_uri': redirect_uri,
            'code': manual_code,
        },
        timeout=20,
    )
    short_res.raise_for_status()
    short_data = short_res.json()
    short_tok = short_data.get('access_token') or (short_data.get('data') or [{}])[0].get('access_token')
    user_id = str(short_data.get('user_id') or (short_data.get('data') or [{}])[0].get('user_id') or '')

    long_res = requests.get(
        'https://graph.instagram.com/access_token',
        params={
            'grant_type': 'ig_exchange_token',
            'client_secret': app_secret,
            'access_token': short_tok,
        },
        timeout=20,
    )
    long_tok = short_tok
    expires_in = 3600
    if long_res.ok:
        ld = long_res.json()
        long_tok = ld.get('access_token', short_tok)
        expires_in = int(ld.get('expires_in', 5184000))

    return update_platform_tokens('instagram', {
        'app_id': app_id,
        'app_secret': app_secret,
        'access_token': long_tok,
        'ig_user_id': user_id,
        'expires_at': time.time() + expires_in,
    })


def run_x_oauth2_flow(
    client_id: str,
    client_secret: str = '',
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    scopes: str = 'tweet.read tweet.write users.read media.write offline.access',
    manual_code: Optional[str] = None,
    open_browser: bool = True,
) -> Dict[str, Any]:
    """Executa o fluxo OAuth 2.0 + PKCE (RFC 7636) do X.com (@umfuturoproximo)."""
    client_id = (client_id or '').strip()
    client_secret = (client_secret or '').strip()
    state = secrets.token_hex(12)
    verifier, challenge = generate_rfc7636_pkce_pair()

    params = {
        'response_type': 'code',
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'scope': scopes,
        'state': state,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
    }
    auth_url = f"https://x.com/i/oauth2/authorize?{urlencode(params)}"

    code = (manual_code or '').strip()
    if not code:
        print("\n🔗 URL de Autorização do X.com (@umfuturoproximo):", flush=True)
        print(f"   {auth_url}\n", flush=True)
        if open_browser:
            webbrowser.open(auth_url)

        parsed_redir = urlparse(redirect_uri)
        is_local = parsed_redir.hostname in ('127.0.0.1', 'localhost')
        if is_local:
            port = parsed_redir.port or 9876
            print(f"⏳ Aguardando autorização no navegador (escutando em {redirect_uri})...", flush=True)
            result = _capture_oauth_code_localhost(port=port)
            if 'code' not in result:
                raise RuntimeError(f"Autorização X.com não retornou código: {result}")
            code = result['code']
        else:
            code = input("Cole aqui o 'code' exibido na página de callback após autorizar no X.com: ").strip()

    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'code': code,
        'grant_type': 'authorization_code',
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'code_verifier': verifier,
    }
    if client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode('utf-8')).decode('ascii')
        headers['Authorization'] = f"Basic {basic}"

    token_res = requests.post(
        'https://api.x.com/2/oauth2/token',
        headers=headers,
        data=data,
        timeout=25,
    )
    if not token_res.ok:
        raise RuntimeError(f"Erro ao trocar código por token no X.com ({token_res.status_code}): {token_res.text}")

    tok = token_res.json()
    if 'access_token' not in tok:
        raise RuntimeError(f"Resposta do X.com sem access_token: {tok}")

    payload: Dict[str, Any] = {
        'client_id': client_id,
        'access_token': tok['access_token'],
        'refresh_token': tok.get('refresh_token', ''),
        'scope': tok.get('scope', scopes),
        'expires_at': time.time() + float(tok.get('expires_in', 7200)),
    }
    if client_secret:
        payload['client_secret'] = client_secret

    # Resolve @username automaticamente
    try:
        me_res = requests.get(
            'https://api.x.com/2/users/me',
            headers={'Authorization': f"Bearer {tok['access_token']}"},
            timeout=15,
        )
        if me_res.ok:
            me_data = me_res.json().get('data') or {}
            if me_data.get('username'):
                payload['username'] = me_data['username']
            if me_data.get('id'):
                payload['user_id'] = me_data['id']
    except Exception:
        pass

    return update_platform_tokens('x', payload)
