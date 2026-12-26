"""
Publicador Oficial YouTube Data API v3 — Shorts + Descrição + Comentário Inicial.

Recursos:
- Autenticação OAuth 2.0 isolada em `data/token_youtube.json` (usa `config/client_secret.json`,
  sem interferir em `data/token.json` das planilhas ou `data/token_analytics.json` do GA4/GSC).
- Upload resumable (`videos.insert`) de vídeos verticais 9:16 (<= 60s), classificados
  automaticamente como YouTube Shorts (categoria 28 — Ciência e Tecnologia).
- Preenche título (com #Shorts) e descrição completa (resumo, destaques e link do portal).
- Opcionalmente publica o 1º comentário via `commentThreads.insert` com resumo e link da matéria
  (útil porque no mobile do YouTube Shorts os comentários ficam em destaque ao lado do vídeo).
- Detecta automaticamente se o app Google Cloud ainda não passou por auditoria YouTube
  (quando o YouTube força `privacyStatus=private` no upload) e reporta no retorno.
"""

import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
CLIENT_SECRET_FILE = BASE_DIR / 'config' / 'client_secret.json'
YOUTUBE_TOKEN_FILE = BASE_DIR / 'data' / 'token_youtube.json'

# youtube.force-ssl cobre comentários e gestão; youtube.upload cobre envio de vídeo
YOUTUBE_SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.force-ssl',
    'https://www.googleapis.com/auth/youtube.readonly',
]


def run_youtube_oauth_flow(
    client_secret_path: Optional[Path] = None,
    token_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Executa o fluxo OAuth 2.0 no navegador e salva `data/token_youtube.json`."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    secret_file = Path(client_secret_path) if client_secret_path else CLIENT_SECRET_FILE
    tok_file = Path(token_path) if token_path else YOUTUBE_TOKEN_FILE

    if not secret_file.exists():
        raise FileNotFoundError(
            f"Credencial OAuth Google não encontrada em: {secret_file}. "
            f"Baixe o client_secret.json no Google Cloud Console (com YouTube Data API v3 ativada)."
        )

    print("\n🔗 Abrindo navegador para autorizar o canal YouTube (upload de Shorts e comentários)...", flush=True)
    print("   ⚠️ Dica: escolha a conta/canal exato onde os Shorts serão publicados.", flush=True)
    print("   ⚠️ Se aparecer 'App não verificado', clique em 'Avançado' -> 'Acessar ... (não seguro)'.\n", flush=True)

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_file), YOUTUBE_SCOPES)
    creds = flow.run_local_server(
        port=0,
        prompt='consent',
        authorization_prompt_message='Abrindo navegador para autorização YouTube...',
        success_message='YouTube autorizado com sucesso! Pode fechar esta aba e voltar ao terminal.',
    )

    tok_file.parent.mkdir(parents=True, exist_ok=True)
    tok_file.write_text(creds.to_json(), encoding='utf-8')
    logger.info("✅ Token YouTube salvo em %s", tok_file)

    pub = YouTubePublisher(client_secret_path=secret_file, token_path=tok_file)
    try:
        info = pub.get_channel_info()
    except Exception as e:
        info = {'warning': str(e)}
    info['token_file'] = str(tok_file)
    return info


class YouTubePublisher:
    """Cliente oficial YouTube Data API v3 para publicação de Shorts e comentários."""

    def __init__(
        self,
        client_secret_path: Optional[Path] = None,
        token_path: Optional[Path] = None,
    ):
        self.client_secret_path = Path(client_secret_path) if client_secret_path else CLIENT_SECRET_FILE
        self.token_path = Path(token_path) if token_path else YOUTUBE_TOKEN_FILE
        self._service = None

    def is_configured(self) -> bool:
        return self.token_path.exists()

    def _get_credentials(self):
        if not self.token_path.exists():
            raise ValueError(
                "YouTube não autenticado. Execute: python main_social.py auth --platform youtube"
            )

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(self.token_path), YOUTUBE_SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("🔄 Renovando token OAuth2 do YouTube...")
                creds.refresh(Request())
                self.token_path.write_text(creds.to_json(), encoding='utf-8')
            else:
                raise RuntimeError(
                    "Token YouTube expirado ou inválido. Reautentique com: "
                    "python main_social.py auth --platform youtube"
                )
        return creds

    def _get_service(self):
        if self._service is None:
            from googleapiclient.discovery import build
            creds = self._get_credentials()
            self._service = build('youtube', 'v3', credentials=creds, cache_discovery=False)
        return self._service

    def get_channel_info(self) -> Dict[str, Any]:
        """Consulta metadados do canal autenticado para validar credenciais e escopos."""
        service = self._get_service()
        resp = service.channels().list(part='snippet,statistics', mine=True).execute()
        items = resp.get('items') or []
        if not items:
            raise RuntimeError(
                "Nenhum canal do YouTube encontrado nesta conta Google. "
                "Verifique se selecionou o canal/conta de marca correto na autorização."
            )
        ch = items[0]
        snip = ch.get('snippet') or {}
        stats = ch.get('statistics') or {}
        return {
            'channel_id': ch.get('id', ''),
            'title': snip.get('title', ''),
            'custom_url': snip.get('customUrl', ''),
            'subscribers': int(stats.get('subscriberCount') or 0),
            'videos': int(stats.get('videoCount') or 0),
        }

    def publish_short(
        self,
        video_path: Path,
        title: str,
        description: str,
        tags: Optional[List[str]] = None,
        privacy_status: str = 'public',
        category_id: str = '28',  # 28 = Science & Technology
        post_comment: bool = True,
        comment_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Envia o vídeo 9:16 (<=60s) como YouTube Short, grava descrição completa e,
        opcionalmente, posta um primeiro comentário com resumo e link do portal.
        """
        from googleapiclient.http import MediaFileUpload

        video_path = Path(video_path).resolve()
        if not video_path.exists():
            raise FileNotFoundError(f"Arquivo MP4 não encontrado para YouTube Shorts: {video_path}")

        clean_title = (title or 'Um Futuro Próximo #Shorts').strip()
        if '#shorts' not in clean_title.lower():
            suffix = ' #Shorts'
            if len(clean_title) + len(suffix) <= 100:
                clean_title += suffix
            else:
                clean_title = clean_title[: 100 - len(suffix)].rstrip(' .,:;-') + suffix
        clean_title = clean_title[:100]

        clean_desc = (description or '').strip()[:4950]
        if '#shorts' not in clean_desc.lower():
            clean_desc = (clean_desc + '\n\n#Shorts').strip()

        clean_tags = self._sanitize_tags(tags or ['Shorts', 'Inteligência Artificial', 'Tecnologia', 'Um Futuro Próximo'])
        requested_privacy = privacy_status if privacy_status in ('public', 'unlisted', 'private') else 'public'

        body: Dict[str, Any] = {
            'snippet': {
                'title': clean_title,
                'description': clean_desc,
                'tags': clean_tags,
                'categoryId': str(category_id),
                'defaultLanguage': 'pt-BR',
                'defaultAudioLanguage': 'pt-BR',
            },
            'status': {
                'privacyStatus': requested_privacy,
                'selfDeclaredMadeForKids': False,
                'embeddable': True,
                'publicStatsViewable': True,
            },
        }

        service = self._get_service()
        media = MediaFileUpload(
            str(video_path),
            mimetype='video/mp4',
            chunksize=4 * 1024 * 1024,
            resumable=True,
        )

        logger.info("📤 Enviando YouTube Short (%s | %.1f MB | privacy=%s)...",
                    video_path.name, video_path.stat().st_size / (1024 * 1024), requested_privacy)
        request = service.videos().insert(
            part='snippet,status',
            body=body,
            media_body=media,
        )

        response = None
        while response is None:
            status_chunk, response = request.next_chunk()
            if status_chunk:
                logger.info("   ⬆️ Progresso upload YouTube: %d%%", int(status_chunk.progress() * 100))

        video_id = response.get('id')
        if not video_id:
            raise RuntimeError(f"YouTube API não retornou video_id: {response}")

        actual_privacy = (response.get('status') or {}).get('privacyStatus', requested_privacy)
        locked_private_by_audit = (requested_privacy != 'private' and actual_privacy == 'private')
        shorts_url = f"https://www.youtube.com/shorts/{video_id}"

        logger.info("✅ YouTube Short enviado! URL: %s (privacidade efetiva: %s)", shorts_url, actual_privacy)
        if locked_private_by_audit:
            logger.warning(
                "⚠️ O YouTube travou este vídeo como 'private' porque o projeto OAuth no Google Cloud "
                "ainda não passou pela verificação/auditoria da YouTube Data API. "
                "Você pode mudar para Público em 1 clique no YouTube Studio (studio.youtube.com)."
            )

        # Publica o 1º comentário (fallback complementar à descrição) quando o vídeo não está privado
        comment_id = None
        comment_status = 'skipped'
        comment_error = None
        if post_comment and (comment_text or '').strip():
            if actual_privacy == 'private':
                comment_status = 'skipped_video_private'
                logger.info("ℹ️ Comentário inicial pulado porque o vídeo está em modo 'private' (YouTube bloqueia comentários em vídeos privados).")
            else:
                # Pequena espera para o ID ficar indexado na API de comentários
                time.sleep(3)
                try:
                    comment_id = self.post_top_level_comment(video_id, comment_text.strip())
                    comment_status = 'posted'
                    logger.info("💬 Primeiro comentário publicado no YouTube Short (comment_id=%s).", comment_id)
                except Exception as c_err:
                    comment_status = 'error'
                    comment_error = str(c_err)
                    logger.warning("⚠️ Short publicado com descrição, mas falhou ao adicionar comentário: %s", c_err)

        return {
            'video_id': video_id,
            'url': shorts_url,
            'watch_url': f"https://www.youtube.com/watch?v={video_id}",
            'title': clean_title,
            'privacy_status': actual_privacy,
            'locked_private_by_audit': locked_private_by_audit,
            'comment_id': comment_id,
            'comment_status': comment_status,
            'comment_error': comment_error,
        }

    def post_top_level_comment(self, video_id: str, text: str) -> str:
        """Insere um comentário de nível superior no vídeo via commentThreads.insert."""
        service = self._get_service()
        body = {
            'snippet': {
                'videoId': video_id,
                'topLevelComment': {
                    'snippet': {
                        'textOriginal': text[:9500],
                    }
                },
            }
        }
        resp = service.commentThreads().insert(part='snippet', body=body).execute()
        return str(resp.get('id', ''))

    @staticmethod
    def _sanitize_tags(tags: List[str]) -> List[str]:
        """Respeita o limite da YouTube API (<= 500 caracteres somados nas tags)."""
        out: List[str] = []
        total = 0
        seen = set()
        for raw in tags:
            t = str(raw or '').strip().lstrip('#').replace('<', '').replace('>', '')
            if not t or t.lower() in seen:
                continue
            if total + len(t) + 2 > 450:
                break
            seen.add(t.lower())
            out.append(t)
            total += len(t) + 2
        return out
