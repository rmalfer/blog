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

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def compute_next_schedule_slot(
    history: Optional[Dict[str, Any]] = None,
    schedule_hours: Optional[List[str]] = None,
    tz_offset_hours: int = -3,
    min_lead_hours: int = 2,
) -> str:
    """
    Calcula o próximo horário fixo livre (em ISO-8601 UTC, ex.: '2026-12-29T11:00:00Z')
    para agendar o Short no YouTube (dando tempo de processamento HD e mantendo cadência fixa).
    Evita colidir com outros Shorts já agendados em `history` (±90 min).
    """
    tz_local = timezone(timedelta(hours=tz_offset_hours))
    now_local = datetime.now(tz_local)
    earliest_local = now_local + timedelta(hours=max(1, min_lead_hours))

    parsed_slots: List[tuple[int, int]] = []
    for raw in (schedule_hours or ['08:00', '13:00', '19:00']):
        try:
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                total_val = int(raw)
                if 0 <= total_val <= 23:
                    hh, mm = total_val, 0
                else:
                    # PyYAML (YAML 1.1) converte HH:MM sem aspas em minutos sexagesimais (ex.: 08:00 -> 480)
                    hh, mm = divmod(total_val, 60)
            else:
                parts = str(raw).strip().split(':')
                hh = int(parts[0])
                mm = int(parts[1]) if len(parts) > 1 else 0
                if len(parts) == 1 and hh >= 24:
                    hh, mm = divmod(hh, 60)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                parsed_slots.append((hh, mm))
        except Exception:
            continue
    if not parsed_slots:
        parsed_slots = [(8, 0), (13, 0), (19, 0)]
    parsed_slots.sort()

    occupied_utc: List[datetime] = []
    for entry in (history or {}).values():
        if not isinstance(entry, dict):
            continue
        raw_sched = entry.get('youtube_scheduled_at') or ''
        if not raw_sched:
            continue
        try:
            dt = datetime.fromisoformat(str(raw_sched).replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            occupied_utc.append(dt.astimezone(timezone.utc))
        except Exception:
            continue

    for day_offset in range(0, 30):
        base_day = (now_local + timedelta(days=day_offset)).date()
        for hh, mm in parsed_slots:
            cand_local = datetime(base_day.year, base_day.month, base_day.day, hh, mm, 0, tzinfo=tz_local)
            if cand_local < earliest_local:
                continue
            cand_utc = cand_local.astimezone(timezone.utc)
            conflict = any(abs((cand_utc - occ).total_seconds()) < 5400 for occ in occupied_utc)
            if not conflict:
                return cand_utc.strftime('%Y-%m-%dT%H:%M:%SZ')

    fallback_utc = (now_local + timedelta(hours=max(2, min_lead_hours))).astimezone(timezone.utc)
    return fallback_utc.strftime('%Y-%m-%dT%H:%M:%SZ')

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
        publish_at: Optional[str] = None,
        thumbnail_path: Optional[Path] = None,
        contains_synthetic_media: bool = True,
    ) -> Dict[str, Any]:
        """
        Envia o vídeo 9:16 (<=60s) como YouTube Short, aplica título limpo (sem #Shorts),
        declara mídia sintética (IA), opcionalmente agenda em horário fixo (`publish_at`),
        sobe miniatura customizada (`thumbnails.set`) e posta o 1º comentário quando público.
        """
        from googleapiclient.http import MediaFileUpload

        video_path = Path(video_path).resolve()
        if not video_path.exists():
            raise FileNotFoundError(f"Arquivo MP4 não encontrado para YouTube Shorts: {video_path}")

        clean_title = (title or 'Um Futuro Próximo').strip()[:100]
        clean_desc = (description or '').strip()[:4950]
        clean_tags = self._sanitize_tags(tags or ['Inteligência Artificial', 'Tecnologia', 'Um Futuro Próximo'])

        is_scheduled = bool((publish_at or '').strip())
        if is_scheduled:
            requested_privacy = 'private'
        else:
            requested_privacy = privacy_status if privacy_status in ('public', 'unlisted', 'private') else 'public'

        status_block: Dict[str, Any] = {
            'privacyStatus': requested_privacy,
            'selfDeclaredMadeForKids': False,
            'embeddable': True,
            'publicStatsViewable': True,
            'containsSyntheticMedia': bool(contains_synthetic_media),
        }
        if is_scheduled:
            status_block['publishAt'] = publish_at.strip()

        body: Dict[str, Any] = {
            'snippet': {
                'title': clean_title,
                'description': clean_desc,
                'tags': clean_tags,
                'categoryId': str(category_id),
                'defaultLanguage': 'pt-BR',
                'defaultAudioLanguage': 'pt-BR',
            },
            'status': status_block,
        }

        service = self._get_service()
        media = MediaFileUpload(
            str(video_path),
            mimetype='video/mp4',
            chunksize=4 * 1024 * 1024,
            resumable=True,
        )

        sched_note = f" | agendado={publish_at}" if is_scheduled else ""
        logger.info("📤 Enviando YouTube Short (%s | %.1f MB | privacy=%s%s)...",
                    video_path.name, video_path.stat().st_size / (1024 * 1024), requested_privacy, sched_note)

        def _execute_upload(req_body: Dict[str, Any]):
            req = service.videos().insert(
                part='snippet,status',
                body=req_body,
                media_body=media,
            )
            resp = None
            while resp is None:
                status_chunk, resp = req.next_chunk()
                if status_chunk:
                    logger.info("   ⬆️ Progresso upload YouTube: %d%%", int(status_chunk.progress() * 100))
            return resp

        try:
            response = _execute_upload(body)
        except Exception as up_err:
            if 'containsSyntheticMedia' in str(up_err):
                logger.warning("⚠️ API rejeitou containsSyntheticMedia no insert; tentando novamente sem o campo...")
                body['status'].pop('containsSyntheticMedia', None)
                media = MediaFileUpload(
                    str(video_path),
                    mimetype='video/mp4',
                    chunksize=4 * 1024 * 1024,
                    resumable=True,
                )
                response = _execute_upload(body)
            else:
                raise

        video_id = response.get('id')
        if not video_id:
            raise RuntimeError(f"YouTube API não retornou video_id: {response}")

        actual_privacy = (response.get('status') or {}).get('privacyStatus', requested_privacy)
        locked_private_by_audit = (not is_scheduled and requested_privacy != 'private' and actual_privacy == 'private')
        shorts_url = f"https://www.youtube.com/shorts/{video_id}"

        logger.info("✅ YouTube Short enviado! URL: %s (privacidade efetiva: %s%s)", shorts_url, actual_privacy, sched_note)
        if locked_private_by_audit:
            logger.warning(
                "⚠️ O YouTube travou este vídeo como 'private' porque o projeto OAuth no Google Cloud "
                "ainda não passou pela verificação/auditoria da YouTube Data API. "
                "Você pode mudar para Público em 1 clique no YouTube Studio (studio.youtube.com)."
            )

        # Upload da miniatura (capa) customizada para Busca, Sugeridos e aba Shorts
        thumbnail_status = 'skipped'
        if thumbnail_path and Path(thumbnail_path).exists():
            try:
                self.set_thumbnail(video_id, Path(thumbnail_path))
                thumbnail_status = 'uploaded'
                logger.info("🖼️ Miniatura customizada aplicada no YouTube Short (%s).", video_id)
            except Exception as t_err:
                thumbnail_status = f"error: {str(t_err)[:140]}"
                logger.warning("⚠️ Short enviado, mas não foi possível aplicar miniatura via API (%s): %s", video_id, t_err)

        # Publica o 1º comentário quando o vídeo já está público (se agendado, fica pendente para o horário)
        comment_id = None
        comment_status = 'skipped'
        comment_error = None
        if post_comment and (comment_text or '').strip():
            if is_scheduled:
                comment_status = 'deferred_until_publish'
                logger.info("🕒 1º comentário adiado até o horário agendado (%s).", publish_at)
            elif actual_privacy == 'private':
                comment_status = 'skipped_video_private'
                logger.info("ℹ️ Comentário inicial pulado porque o vídeo está em modo 'private' (YouTube bloqueia comentários em vídeos privados).")
            else:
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
            'shorts_url': shorts_url,
            'watch_url': f"https://www.youtube.com/watch?v={video_id}",
            'title': clean_title,
            'privacy_status': 'scheduled' if is_scheduled else actual_privacy,
            'scheduled_publish_at': publish_at.strip() if is_scheduled else None,
            'locked_private_by_audit': locked_private_by_audit,
            'thumbnail_status': thumbnail_status,
            'contains_synthetic_media': bool(contains_synthetic_media),
            'comment_id': comment_id,
            'comment_status': comment_status,
            'comment_error': comment_error,
        }

    def set_thumbnail(self, video_id: str, thumbnail_path: Path) -> Dict[str, Any]:
        """Envia miniatura JPG/PNG customizada para um vídeo ou Short via `thumbnails.set`."""
        from googleapiclient.http import MediaFileUpload

        tpath = Path(thumbnail_path).resolve()
        if not tpath.exists():
            raise FileNotFoundError(f"Miniatura não encontrada: {tpath}")
        mime = 'image/png' if tpath.suffix.lower() == '.png' else 'image/jpeg'
        service = self._get_service()
        media = MediaFileUpload(str(tpath), mimetype=mime, resumable=False)
        return service.thumbnails().set(videoId=video_id, media_body=media).execute()

    def update_video_metadata(
        self,
        video_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        tags: Optional[List[str]] = None,
        contains_synthetic_media: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Atualiza metadados (título, descrição, tags e containsSyntheticMedia) de um vídeo
        já publicado no YouTube preservando categoryId, privacidade e demais campos.
        """
        service = self._get_service()
        existing = service.videos().list(part='snippet,status', id=video_id).execute()
        items = existing.get('items') or []
        if not items:
            raise RuntimeError(f"Vídeo '{video_id}' não encontrado na conta YouTube autenticada.")

        cur = items[0]
        snip = dict(cur.get('snippet') or {})
        stat = dict(cur.get('status') or {})

        new_snippet: Dict[str, Any] = {
            'title': (title.strip()[:100] if title is not None else snip.get('title', 'Um Futuro Próximo')),
            'description': (description.strip()[:4950] if description is not None else snip.get('description', '')),
            'categoryId': str(snip.get('categoryId') or '28'),
            'defaultLanguage': snip.get('defaultLanguage') or 'pt-BR',
            'defaultAudioLanguage': snip.get('defaultAudioLanguage') or 'pt-BR',
        }
        if tags is not None:
            new_snippet['tags'] = self._sanitize_tags(tags)
        elif snip.get('tags'):
            new_snippet['tags'] = snip['tags']

        new_status: Dict[str, Any] = {
            'privacyStatus': stat.get('privacyStatus', 'public'),
            'selfDeclaredMadeForKids': bool(stat.get('selfDeclaredMadeForKids', False)),
            'embeddable': bool(stat.get('embeddable', True)),
            'publicStatsViewable': bool(stat.get('publicStatsViewable', True)),
        }
        if stat.get('publishAt'):
            new_status['publishAt'] = stat['publishAt']
        if contains_synthetic_media is not None:
            new_status['containsSyntheticMedia'] = bool(contains_synthetic_media)

        body = {'id': video_id, 'snippet': new_snippet, 'status': new_status}
        try:
            resp = service.videos().update(part='snippet,status', body=body).execute()
        except Exception as err:
            if 'containsSyntheticMedia' in str(err):
                body['status'].pop('containsSyntheticMedia', None)
                resp = service.videos().update(part='snippet,status', body=body).execute()
            else:
                raise
        return {
            'video_id': video_id,
            'title': (resp.get('snippet') or {}).get('title', new_snippet['title']),
            'privacy_status': (resp.get('status') or {}).get('privacyStatus', new_status['privacyStatus']),
            'contains_synthetic_media': (resp.get('status') or {}).get('containsSyntheticMedia'),
        }

    def flush_pending_comments(self, history: Dict[str, Any]) -> int:
        """
        Publica o 1º comentário adiado para Shorts agendados cujo horário (`youtube_scheduled_at`)
        já passou. Retorna a quantidade de comentários postados.
        """
        if not self.is_configured() or not history:
            return 0
        now_utc = datetime.now(timezone.utc)
        posted = 0
        for slug, entry in history.items():
            if not isinstance(entry, dict):
                continue
            pending = (entry.get('youtube_pending_comment') or '').strip()
            vid_id = (entry.get('youtube_video_id') or '').strip()
            sched_raw = (entry.get('youtube_scheduled_at') or '').strip()
            if not pending or not vid_id:
                continue
            if sched_raw:
                try:
                    sched_dt = datetime.fromisoformat(sched_raw.replace('Z', '+00:00'))
                    if sched_dt.tzinfo is None:
                        sched_dt = sched_dt.replace(tzinfo=timezone.utc)
                    if now_utc < (sched_dt + timedelta(minutes=2)):
                        continue
                except Exception:
                    continue
            try:
                cid = self.post_top_level_comment(vid_id, pending)
                entry['youtube_comment_id'] = cid
                entry['youtube_status'] = 'published'
                entry['youtube_privacy'] = 'public'
                entry.pop('youtube_pending_comment', None)
                posted += 1
                logger.info("💬 Comentário adiado publicado no Short '%s' (%s).", slug, vid_id)
            except Exception as err:
                logger.debug("Aviso ao publicar comentário adiado de '%s': %s", slug, err)
        return posted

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
