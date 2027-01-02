"""
Gerador de roteiros curtos (18-26s), manchetes de impacto, bullets de carrossel,
legendas otimizadas com CTA para o portal (Instagram, TikTok, YouTube Shorts e X)
e prompts para Google Flow via Ollama local.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger(__name__)

CATEGORY_HASHTAGS = {
    'inteligencia-artificial': [
        '#InteligenciaArtificial', '#IA', '#Tecnologia', '#Inovacao',
        '#Futuro', '#TechNews', '#MachineLearning', '#UmFuturoProximo',
    ],
    'robos-humanoides': [
        '#RobosHumanoides', '#Robotica', '#InteligenciaArtificial', '#Tecnologia',
        '#Futuro', '#Automacao', '#Inovacao', '#UmFuturoProximo',
    ],
    'saude-biotec': [
        '#Biotecnologia', '#SaudeDigital', '#InteligenciaArtificial', '#Ciencia',
        '#MedicinaDoFuturo', '#Inovacao', '#Tecnologia', '#UmFuturoProximo',
    ],
    'exploracao-espacial': [
        '#ExploracaoEspacial', '#Foguetes', '#Espaco', '#SpaceX',
        '#Astronomia', '#Ciencia', '#Tecnologia', '#UmFuturoProximo',
    ],
    'startups-futuro': [
        '#Startups', '#Tecnologia', '#Inovacao', '#InteligenciaArtificial',
        '#MercadoTech', '#Investimentos', '#Futuro', '#UmFuturoProximo',
    ],
}


def _strip_html(html_text: str) -> str:
    if not html_text:
        return ''
    txt = re.sub(r'<script[\s\S]*?</script>', ' ', html_text, flags=re.I)
    txt = re.sub(r'<style[\s\S]*?</style>', ' ', txt, flags=re.I)
    txt = re.sub(r'<[^>]+>', ' ', txt)
    txt = (
        txt.replace('&nbsp;', ' ')
        .replace('&ldquo;', '"')
        .replace('&rdquo;', '"')
        .replace('&amp;', '&')
        .replace('&quot;', '"')
        .replace('&#39;', "'")
    )
    return re.sub(r'\s+', ' ', txt).strip()


def _extract_existing_bullets(html_text: str) -> List[str]:
    if not html_text:
        return []
    items = re.findall(r'<li[^>]*>([\s\S]*?)</li>', html_text, flags=re.I)
    cleaned = []
    for raw in items:
        txt = _strip_html(raw)
        # Se o bullet tiver 'Título: explicação', aproveita a parte mais concisa
        if ':' in txt and 18 <= len(txt.split(':', 1)[1].strip()) <= 82:
            txt = txt.split(':', 1)[1].strip()
        if 18 <= len(txt) <= 180:
            cleaned.append(_shorten_bullet(txt, max_chars=76))
        if len(cleaned) >= 3:
            break
    return cleaned


def _shorten_bullet(text: str, max_chars: int = 76) -> str:
    txt = re.sub(r'\s+', ' ', (text or '').strip()).strip('▪•-* ')
    if not txt:
        return ''
    if len(txt) <= max_chars:
        return txt.rstrip('.,;: ') + '.'
    cut = txt[: max_chars - 1].rsplit(' ', 1)[0].rstrip('.,;:- ')
    return (cut or txt[: max_chars - 1]).rstrip('.,;:- ') + '.'


class SocialScriptGenerator:
    """Gera pacotes completos de copy e roteiro audiovisual usando Ollama (Gemma 4:12b)."""

    def __init__(
        self,
        base_url: str = 'http://localhost:11434',
        model: str = 'gemma4:12b',
        portal_base_url: str = 'https://umfuturoproximo.com.br',
        social_handle: str = '@umfuturoproximonews',
    ):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.portal_base_url = portal_base_url.rstrip('/')
        self.social_handle = social_handle if social_handle.startswith('@') else f'@{social_handle}'

    def is_available(self) -> bool:
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=4)
            return r.status_code == 200
        except Exception:
            return False

    def generate_package(self, article: Dict[str, Any]) -> Dict[str, Any]:
        """
        Recebe um dicionário de artigo (title, slug, excerpt, content, category_name, category_slug)
        e retorna todos os textos prontos para vídeo 9:16, carrossel, Google Flow, Instagram e TikTok.
        """
        title = (article.get('title') or '').strip()
        slug = (article.get('slug') or '').strip()
        cat_name = article.get('category_name') or 'Inteligência Artificial'
        cat_slug = article.get('category_slug') or 'inteligencia-artificial'
        article_url = article.get('url') or f"{self.portal_base_url}/noticia/{slug}"
        portal_domain = self.portal_base_url.replace('https://', '').replace('http://', '')

        plain_body = _strip_html(article.get('content') or article.get('excerpt') or '')
        excerpt = _strip_html(article.get('excerpt') or '') or plain_body[:240]
        existing_bullets = _extract_existing_bullets(article.get('content') or '')

        hashtags = CATEGORY_HASHTAGS.get(cat_slug, CATEGORY_HASHTAGS['inteligencia-artificial'])

        ai_data = None
        if self.is_available():
            ai_data = self._generate_with_ollama(
                title=title,
                category_name=cat_name,
                excerpt=excerpt,
                plain_body=plain_body[:2600],
            )

        if not ai_data:
            ai_data = self._build_fallback(
                title=title,
                category_name=cat_name,
                excerpt=excerpt,
                plain_body=plain_body,
                existing_bullets=existing_bullets,
            )

        raw_hook = ai_data.get('hook_headline') or title
        hook_headline_marked = self._clean_marked_headline(raw_hook, fallback=title)
        hook_headline = re.sub(r'\*\*([^*]+)\*\*', r'\1', hook_headline_marked).strip()
        subheadline = (ai_data.get('subheadline') or excerpt[:80]).strip()

        bullets = [
            _shorten_bullet(b, max_chars=76)
            for b in (ai_data.get('bullets') or [])
            if isinstance(b, str) and len(b.strip()) > 10
        ][:3]
        if len(bullets) < 3:
            for eb in existing_bullets:
                if eb and eb not in bullets:
                    bullets.append(eb)
                if len(bullets) >= 3:
                    break
        while len(bullets) < 3:
            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', plain_body) if len(s.strip()) > 25]
            candidate = sentences[len(bullets)] if len(sentences) > len(bullets) else excerpt
            bullets.append(_shorten_bullet(candidate, max_chars=76) if candidate else hook_headline)

        summary_hook = (ai_data.get('caption_hook') or hook_headline).strip()
        summary_body = (ai_data.get('caption_summary') or excerpt).strip()

        comment_cta_keyword, comment_cta_question = self._resolve_comment_cta(
            ai_keyword=ai_data.get('comment_cta_keyword') or '',
            ai_question=ai_data.get('comment_cta_question') or '',
            title=title,
            category_slug=cat_slug,
        )
        narration = self._ensure_narration_cta(
            ai_data.get('narration_script') or '',
            fallback_title=hook_headline,
            fallback_excerpt=excerpt,
            cta_question=comment_cta_question,
            cta_keyword=comment_cta_keyword,
        )

        bullets_block = "\n".join(f"▪ {b}" for b in bullets[:3])
        ig_tags = " ".join(hashtags[:8])
        tt_tags = " ".join(hashtags[:6])
        yt_tags_str = " ".join(hashtags[:3])

        instagram_caption = (
            f"🚨 {summary_hook}\n\n"
            f"{summary_body}\n\n"
            f"📌 Destaques da reportagem:\n"
            f"{bullets_block}\n\n"
            f"💬 {comment_cta_question}\n\n"
            f"👉 Leia a matéria completa e a análise técnica no portal:\n"
            f"🌐 {portal_domain} (link clicável na bio {self.social_handle})\n"
            f"🔗 Link direto: {article_url}\n\n"
            f"✍️ Análise editorial: Riccardo Malfer | Um Futuro Próximo\n\n"
            f"{ig_tags}"
        )

        tiktok_caption = (
            f"🚨 {summary_hook}\n\n"
            f"{summary_body}\n\n"
            f"💬 {comment_cta_question}\n\n"
            f"👉 Leia a matéria completa no portal {portal_domain} "
            f"(link direto na bio {self.social_handle})\n\n"
            f"{tt_tags}"
        )
        if len(tiktok_caption) > 2000:
            tiktok_caption = tiktok_caption[:1995] + "..."

        # --- YOUTUBE SHORTS (Título <= 55 chars sem #Shorts + Descrição SEO + 1º Comentário pergunta) ---
        youtube_title = self._build_youtube_shorts_title(
            ai_data.get('youtube_title') or '',
            hook_headline,
            title,
        )
        youtube_description = (
            f"{summary_hook}\n\n"
            f"{summary_body}\n\n"
            f"📌 Principais pontos:\n"
            f"{bullets_block}\n\n"
            f"📰 Reportagem completa em {portal_domain}/noticia/{slug}\n"
            f"✍️ Riccardo Malfer | Um Futuro Próximo\n\n"
            f"{yt_tags_str}"
        )
        if len(youtube_description) > 4900:
            youtube_description = youtube_description[:4895] + "..."

        youtube_comment = (
            f"💬 {comment_cta_question}\n\n"
            f"Comenta {comment_cta_keyword} aqui embaixo! 👇"
            if comment_cta_keyword.lower() not in comment_cta_question.lower()
            else f"💬 {comment_cta_question} 👇"
        )
        youtube_tags = [cat_name, 'Um Futuro Próximo', 'Tecnologia', 'Inovação'] + [
            h.lstrip('#') for h in hashtags[:5]
        ]

        # --- X.COM (@umfuturoproximo — Post com link <= 280 chars + versão thread/reply) ---
        x_tags = hashtags[:2]
        x_post_text = self._build_x_post_inline(
            hook=summary_hook,
            summary=summary_body,
            article_url=article_url,
            tags=x_tags,
        )
        x_post_text_no_link = self._build_x_post_no_link(
            hook=summary_hook,
            summary=summary_body,
            tags=x_tags,
        )
        x_reply_text = self._build_x_reply_link(
            article_url=article_url,
            portal_domain=portal_domain,
            bullet=bullets[0] if bullets else '',
        )

        flow_prompt = (
            ai_data.get('google_flow_prompt')
            or (
                f"Cinematic 9:16 vertical high-tech editorial B-roll illustrating: {title}. "
                f"Photorealistic lighting, subtle slow camera dolly-in, shallow depth of field, "
                f"clean futuristic atmosphere with subtle emerald green (#00D66C) accent reflections, "
                f"no gibberish text overlays, broadcast journalism aesthetic, 24fps smooth motion."
            )
        )

        return {
            'title': title,
            'slug': slug,
            'category_name': cat_name,
            'category_slug': cat_slug,
            'article_url': article_url,
            'links_hub_url': f"{self.portal_base_url}/links",
            'hook_headline': hook_headline,
            'hook_headline_marked': hook_headline_marked,
            'subheadline': subheadline,
            'narration_script': narration,
            'comment_cta_keyword': comment_cta_keyword,
            'comment_cta_question': comment_cta_question,
            'bullets': bullets[:3],
            'instagram_caption': instagram_caption,
            'tiktok_caption': tiktok_caption,
            'youtube_title': youtube_title,
            'youtube_description': youtube_description,
            'youtube_comment': youtube_comment,
            'youtube_tags': youtube_tags,
            'x_post_text': x_post_text,
            'x_post_text_no_link': x_post_text_no_link,
            'x_reply_text': x_reply_text,
            'hashtags': hashtags,
            'google_flow_prompt': flow_prompt,
        }

    def _generate_with_ollama(
        self,
        title: str,
        category_name: str,
        excerpt: str,
        plain_body: str,
    ) -> Optional[Dict[str, Any]]:
        prompt = f"""Analise a notícia abaixo de 'Um Futuro Próximo' e gere um JSON estrito para vídeo curto de alta retenção (Instagram Reels e TikTok).

EDITORIA: {category_name}
TÍTULO ORIGINAL: {title}
RESUMO: {excerpt}
TRECHO DA MATÉRIA:
{plain_body}

Retorne APENAS um objeto JSON válido com exatamente estas chaves:
{{
  "hook_headline": "Manchete-gancho magnética e curta para o topo do vídeo (máximo 62 caracteres, sem emojis, em pt-BR). Envolva entre **asteriscos duplos** apenas 1 ou 2 expressões-chave de maior impacto (2 a 3 palavras cada) para destaque visual verde, ex: O que separa um **protótipo de IA** de um **sistema real** em produção?",
  "youtube_title": "Título curto para YouTube Shorts (36 a 52 caracteres, SEM hashtags, SEM #Shorts, SEM emojis). Coloque o gancho nas 3 primeiras palavras e coloque EXATAMENTE 1 palavra ou expressão curta em MAIÚSCULAS para destaque (ex.: Por que robôs treinam em GPU antes de andar).",
  "subheadline": "Subtítulo complementar direto de 1 linha (máximo 60 caracteres)",
  "comment_cta_keyword": "UMA ÚNICA PALAVRA em MAIÚSCULAS (sem espaços) ligada à notícia para o espectador comentar no final (ex.: GPU, ROBÔ, LOCAL, AGENTE, DADOS, CHIP, SIM)",
  "comment_cta_question": "Frase curta de encerramento (7 a 13 palavras) pedindo esse comentário de uma palavra no fim do vídeo (ex.: Você rodaria IA no seu PC? Comenta LOCAL.)",
  "narration_script": "Roteiro falado natural em português do Brasil com 44 a 56 palavras (cerca de 18 a 22 segundos). Comece direto no fato ou número mais surpreendente nos primeiros 2 segundos (sem saudações), NÃO peça para se inscrever no meio, NÃO diga 'link da bio', desenvolva a virada prática com ritmo ágil e encerre exatamente com a frase de comment_cta_question.",
  "bullets": [
    "Destaque factual 1 ultra-conciso para card rápido (40 a 68 caracteres)",
    "Destaque técnico 2 ultra-conciso para card rápido (40 a 68 caracteres)",
    "Impacto prático 3 ultra-conciso para card rápido (40 a 68 caracteres)"
  ],
  "caption_hook": "Frase de abertura magnética de 1 linha para a legenda da rede social (sem clichês de IA)",
  "caption_summary": "Parágrafo curto de 2 a 3 frases explicando a notícia com clareza jornalística",
  "google_flow_prompt": "Prompt visual cinematográfico em inglês (2 a 3 frases) para animar a cena no Google Flow (Veo) em 9:16 vertical com movimento de câmera sutil e realista, sem texto escrito na cena"
}}"""

        payload = {
            'model': self.model,
            'prompt': prompt,
            'system': (
                "Você é editor-chefe de vídeos curtos de tecnologia do portal Um Futuro Próximo. "
                "Responda exclusivamente com JSON válido, sem blocos markdown, fiel aos dados reais da matéria."
            ),
            'format': 'json',
            'think': False,
            'stream': False,
            'keep_alive': 0,
            'options': {
                'temperature': 0.65,
                'num_predict': 900,
                'num_ctx': 4096,
            },
        }
        try:
            resp = requests.post(f"{self.base_url}/api/generate", json=payload, timeout=90)
            resp.raise_for_status()
            raw = (resp.json().get('response') or '').strip()
            raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.I)
            raw = re.sub(r'\s*```$', '', raw)
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get('narration_script'):
                logger.info("✅ Roteiro social gerado via Ollama (%s) para '%s'", self.model, title[:55])
                return parsed
        except Exception as e:
            logger.warning("⚠️ Falha ao gerar roteiro JSON no Ollama (%s). Usando fallback determinístico.", e)
        return None

    @staticmethod
    def _clean_headline(headline: str, fallback: str) -> str:
        clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', headline or '')
        clean = re.sub(r'\s+', ' ', clean).strip().strip('"\'')
        if not clean:
            clean = fallback
        if len(clean) > 78:
            cut = clean[:76].rsplit(' ', 1)[0]
            clean = cut.rstrip('.,;:- ')
        return clean

    @classmethod
    def _clean_marked_headline(cls, headline: str, fallback: str) -> str:
        raw = re.sub(r'\s+', ' ', (headline or '').strip()).strip('"\'')
        if not raw:
            raw = fallback
        plain = re.sub(r'\*\*([^*]+)\*\*', r'\1', raw)
        if len(plain) > 78:
            # Preserva texto limpo truncado e deixa o auto-highlighter do media_builder marcar os termos-chave
            return cls._clean_headline(plain, fallback)
        return raw

    @staticmethod
    def _resolve_comment_cta(
        ai_keyword: str,
        ai_question: str,
        title: str,
        category_slug: str,
    ) -> tuple[str, str]:
        """Garante uma palavra-chave única em MAIÚSCULAS e uma frase curta pedindo comentário de 1 palavra."""
        kw = re.sub(r'[^A-Za-zÀ-ÿ0-9]', '', (ai_keyword or '').strip().split()[0] if (ai_keyword or '').strip() else '').upper()
        if not kw or len(kw) < 2 or len(kw) > 14:
            t_low = (title or '').lower()
            if any(k in t_low for k in ('robô', 'robo', 'humanoide', 'escada', 'bateria')):
                kw = 'ROBÔ'
            elif any(k in t_low for k in ('gpu', 'servidor', 'nuvem', 'local', 'ollama')):
                kw = 'LOCAL'
            elif any(k in t_low for k in ('agente', 'mcp', 'protocolo')):
                kw = 'AGENTE'
            elif any(k in t_low for k in ('chip', 'cérebro', 'cerebro', 'neural')):
                kw = 'CHIP'
            elif any(k in t_low for k in ('foguete', 'spacex', 'starship', 'nasa', 'satélite', 'satelite', 'órbita', 'orbita', 'marte', 'lua', 'lunar', 'espacial', 'espaço', 'espaco', 'astronauta', 'blue origin')):
                kw = 'ESPAÇO'
            elif any(k in t_low for k in ('saúde', 'saude', 'vacina', 'câncer', 'cancer', 'alzheimer', 'cérebro', 'genoma', 'dna', 'crispr', 'medicina', 'médic', 'medic', 'biotec', 'longevidade', 'clínic', 'clinic')):
                kw = 'SAÚDE'
            elif any(k in t_low for k in ('vetorial', 'pgvector', 'rag', 'banco', 'dados')):
                kw = 'DADOS'
            elif category_slug == 'robos-humanoides':
                kw = 'ROBÔ'
            elif category_slug == 'exploracao-espacial':
                kw = 'ESPAÇO'
            elif category_slug == 'saude-biotec':
                kw = 'SAÚDE'
            else:
                kw = 'IA'

        q = re.sub(r'\s+', ' ', (ai_question or '').strip()).strip('"\'')
        if not q or len(q) < 12 or 'comenta' not in q.lower():
            if kw == 'ROBÔ':
                q = 'Você teria um robô desses? Comenta ROBÔ.'
            elif kw == 'LOCAL':
                q = 'Você prefere IA no seu PC ou na nuvem? Comenta LOCAL.'
            elif kw == 'AGENTE':
                q = 'Você já usa agentes de IA no trabalho? Comenta AGENTE.'
            elif kw == 'CHIP':
                q = 'Você usaria essa tecnologia no futuro? Comenta CHIP.'
            elif kw == 'DADOS':
                q = 'Você usaria isso no seu projeto? Comenta DADOS.'
            elif kw == 'ESPAÇO':
                q = 'Você viajaria para o espaço? Comenta ESPAÇO.'
            elif kw == 'SAÚDE':
                q = 'Você confiaria na IA para diagnósticos médicos? Comenta SAÚDE.'
            else:
                q = f'Você acha que isso muda o mercado? Comenta {kw}.'
        if not q.endswith(('.', '!', '?')):
            q += '.'
        return kw, q

    @staticmethod
    def _ensure_narration_cta(
        narration: str,
        fallback_title: str,
        fallback_excerpt: str,
        cta_question: str = '',
        cta_keyword: str = 'IA',
    ) -> str:
        txt = re.sub(r'\s+', ' ', narration or '').strip()
        if len(txt.split()) < 16:
            base = f"{fallback_title}. {fallback_excerpt}".strip()
            txt = base[:300].rsplit(' ', 1)[0].rstrip('.,;: ') + '.'
        # Remove encerramentos legados passivos ("link da bio", "se inscreve") que derrubam retenção no YouTube Shorts
        txt = re.sub(
            r'(?:Leia a (?:análise|matéria|reportagem) completa[^.]*|A análise completa está no link da bio)\.?',
            '',
            txt,
            flags=re.I,
        ).strip()
        lower = txt.lower()
        if 'comenta' not in lower:
            ending = (cta_question or f"Comenta {cta_keyword} se você curtiu essa novidade.").strip()
            txt = txt.rstrip(' ')
            if txt and not txt.endswith(('.', '!', '?')):
                txt += '.'
            txt = f"{txt} {ending}".strip()
        return txt

    @staticmethod
    def _build_fallback(
        title: str,
        category_name: str,
        excerpt: str,
        plain_body: str,
        existing_bullets: List[str],
    ) -> Dict[str, Any]:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', plain_body) if len(s.strip()) > 30]
        lead = excerpt or (sentences[0] if sentences else title)
        second = sentences[1] if len(sentences) > 1 else ''
        narration = f"{title}. {lead} {second}".strip()
        words = narration.split()
        if len(words) > 44:
            narration = " ".join(words[:43]).rstrip('.,;: ') + '.'

        bullets = list(existing_bullets[:3])
        for s in sentences[:4]:
            if len(bullets) >= 3:
                break
            short_s = _shorten_bullet(s, max_chars=74)
            if short_s and short_s not in bullets:
                bullets.append(short_s)

        clean_hook = title if len(title) <= 62 else (title[:62].rsplit(' ', 1)[0].rstrip('.,;:- ') or title[:62])
        return {
            'hook_headline': clean_hook,
            'youtube_title': '',
            'subheadline': f"Novo destaque em {category_name}",
            'comment_cta_keyword': '',
            'comment_cta_question': '',
            'narration_script': narration,
            'bullets': bullets[:3],
            'caption_hook': title,
            'caption_summary': lead,
            'google_flow_prompt': (
                f"Cinematic 9:16 vertical tech news B-roll representing {title}. "
                f"Realistic lighting, gentle camera push-in, modern laboratory and engineering atmosphere, no text."
            ),
        }

    @staticmethod
    def _build_youtube_shorts_title(
        ai_yt_title: str = '',
        hook_headline: str = '',
        fallback_title: str = '',
        max_chars: int = 55,
    ) -> str:
        """
        Monta título magnético para YouTube Shorts (<= 55 chars), SEM #Shorts e SEM hashtags,
        com o gancho nas primeiras palavras e 1 palavra-chave em MAIÚSCULAS.
        """
        raw = (ai_yt_title or hook_headline or fallback_title or 'Um Futuro Próximo').strip()
        base = re.sub(r'#\S+', '', raw)
        base = re.sub(r'\*\*([^*]+)\*\*', r'\1', base)
        base = re.sub(r'\s+', ' ', base).strip(' -|:•"\'')

        # Se passar do limite, encurta de forma limpa sem deixar preposição/artigo solto no final
        dangling_end = {
            'a', 'o', 'as', 'os', 'um', 'uma', 'uns', 'umas', 'de', 'da', 'do', 'das', 'dos',
            'em', 'no', 'na', 'nos', 'nas', 'para', 'pra', 'por', 'com', 'sem', 'sob', 'sobre',
            'e', 'ou', 'que', 'se', 'só', 'ao', 'aos', 'à', 'às', 'seu', 'sua', 'seus', 'suas',
        }
        if len(base) > max_chars:
            cut = base[:max_chars].rsplit(' ', 1)[0].rstrip(' .,:;—–-')
            base = cut or base[:max_chars].rstrip(' .,:;—–-')
            words_trim = base.split()
            while len(words_trim) > 3 and words_trim[-1].lower().strip('?!.,:;') in dangling_end:
                words_trim.pop()
            base = ' '.join(words_trim).rstrip(' .,:;—–-')

        # Garante exatamente 1 termo forte em MAIÚSCULAS (evita título 100% gritado ou 0% destaque)
        words = base.split()
        caps_words = [w for w in words if len(re.sub(r'[^A-Za-zÀ-ÿ]', '', w)) >= 2 and w.isupper()]
        if not caps_words and words:
            priority_re = re.compile(
                r'^(gpu|gpus|ia|rag|mcp|llm|llms|robôs?|humanoides?|produção|local|locais|nuvem|'
                r'erro|custo|segredo|chip|cérebro|escadas|bateria|baterias|louça|agentes?|dados|evals)$',
                flags=re.I,
            )
            promoted = False
            for idx, w in enumerate(words):
                clean_w = re.sub(r'[^A-Za-zÀ-ÿ0-9]', '', w)
                if priority_re.match(clean_w):
                    words[idx] = w.upper()
                    promoted = True
                    break
            if not promoted:
                # Promove a palavra mais longa/significativa da metade final
                best_idx = max(range(len(words)), key=lambda i: len(re.sub(r'[^A-Za-zÀ-ÿ]', '', words[i])))
                if len(re.sub(r'[^A-Za-zÀ-ÿ]', '', words[best_idx])) >= 4:
                    words[best_idx] = words[best_idx].upper()
            base = ' '.join(words)

        return base[:60].strip()

    @staticmethod
    def _x_weighted_len(text: str) -> int:
        """
        Estima o comprimento ponderado aceito pelo X.com (limite 280):
        - Qualquer URL http(s) conta exatamente 23 caracteres (encurtamento t.co).
        - Caracteres fora do plano BMP (emojis) contam 2 caracteres.
        """
        urls = re.findall(r'https?://\S+', text or '')
        without_urls = re.sub(r'https?://\S+', '', text or '')
        total = len(urls) * 23
        for ch in without_urls:
            total += 2 if ord(ch) > 0xFFFF else 1
        return total

    @classmethod
    def _truncate_for_x(cls, text: str, max_weight: int) -> str:
        txt = re.sub(r'\s+', ' ', (text or '').strip())
        if max_weight <= 0 or not txt:
            return ''
        if cls._x_weighted_len(txt) <= max_weight:
            return txt
        words = txt.split(' ')
        acc = ''
        for w in words:
            cand = f"{acc} {w}".strip() if acc else w
            if cls._x_weighted_len(cand + '...') > max_weight:
                break
            acc = cand
        if not acc:
            return txt[: max(1, max_weight - 3)].rstrip('.,;:- ') + '...'
        return acc.rstrip('.,;:- ') + '...'

    @classmethod
    def _build_x_post_inline(
        cls,
        hook: str,
        summary: str,
        article_url: str,
        tags: List[str],
    ) -> str:
        """Monta post do X.com (<= 274 weighted chars) com manchete, resumo conciso, link direto e hashtags."""
        tags_line = " ".join(tags[:2]).strip()
        footer = f"👉 Leia completo: {article_url}"
        if tags_line:
            footer += f"\n\n{tags_line}"

        limit = 274  # margem segura abaixo de 280
        footer_w = cls._x_weighted_len(footer)
        clean_hook = re.sub(r'\s+', ' ', (hook or '').strip())
        clean_summary = re.sub(r'\s+', ' ', (summary or '').strip())

        # Tenta hook + resumo + footer
        first_sentence = re.split(r'(?<=[.!?])\s+', clean_summary)[0].strip() if clean_summary else ''
        if first_sentence and first_sentence.lower() not in clean_hook.lower():
            candidate = f"🚨 {clean_hook}\n\n{first_sentence}\n\n{footer}"
            if cls._x_weighted_len(candidate) <= limit:
                return candidate
            avail_for_summary = limit - cls._x_weighted_len(f"🚨 {clean_hook}\n\n\n\n{footer}")
            if avail_for_summary >= 55:
                short_sum = cls._truncate_for_x(first_sentence, avail_for_summary)
                cand2 = f"🚨 {clean_hook}\n\n{short_sum}\n\n{footer}"
                if cls._x_weighted_len(cand2) <= limit:
                    return cand2

        # Fallback: apenas hook + footer
        avail_hook = limit - cls._x_weighted_len(f"🚨 \n\n{footer}")
        short_hook = cls._truncate_for_x(clean_hook, avail_hook)
        return f"🚨 {short_hook}\n\n{footer}"

    @classmethod
    def _build_x_post_no_link(cls, hook: str, summary: str, tags: List[str]) -> str:
        """Monta post principal do X.com sem link externo (para uso com --x-link-mode reply)."""
        tags_line = " ".join(tags[:2]).strip()
        cta_line = "👇 Link completo da matéria na resposta abaixo."
        footer = f"{cta_line}\n\n{tags_line}" if tags_line else cta_line
        limit = 274
        clean_hook = re.sub(r'\s+', ' ', (hook or '').strip())
        clean_summary = re.sub(r'\s+', ' ', (summary or '').strip())
        first_sentence = re.split(r'(?<=[.!?])\s+', clean_summary)[0].strip() if clean_summary else ''

        if first_sentence and first_sentence.lower() not in clean_hook.lower():
            avail = limit - cls._x_weighted_len(f"🚨 {clean_hook}\n\n\n\n{footer}")
            if avail >= 50:
                short_sum = cls._truncate_for_x(first_sentence, avail)
                cand = f"🚨 {clean_hook}\n\n{short_sum}\n\n{footer}"
                if cls._x_weighted_len(cand) <= limit:
                    return cand

        avail_hook = limit - cls._x_weighted_len(f"🚨 \n\n{footer}")
        short_hook = cls._truncate_for_x(clean_hook, avail_hook)
        return f"🚨 {short_hook}\n\n{footer}"

    @classmethod
    def _build_x_reply_link(cls, article_url: str, portal_domain: str, bullet: str = '') -> str:
        """Monta resposta imediata da thread no X.com com link clicável para o portal."""
        prefix = f"📌 {bullet}\n\n" if bullet else ''
        candidate = f"{prefix}📰 Leia a reportagem completa e a análise técnica em {portal_domain}:\n🔗 {article_url}"
        if cls._x_weighted_len(candidate) <= 274:
            return candidate
        return f"📰 Leia a reportagem completa em {portal_domain}:\n🔗 {article_url}"
