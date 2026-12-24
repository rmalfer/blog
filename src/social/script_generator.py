"""
Gerador de roteiros curtos (18-26s), manchetes de impacto, bullets de carrossel,
legendas otimizadas com CTA para o portal e prompts para Google Flow via Ollama local.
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
        narration = self._ensure_narration_cta(
            ai_data.get('narration_script') or '',
            fallback_title=hook_headline,
            fallback_excerpt=excerpt,
        )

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

        bullets_block = "\n".join(f"▪ {b}" for b in bullets[:3])
        ig_tags = " ".join(hashtags[:8])
        tt_tags = " ".join(hashtags[:6])

        instagram_caption = (
            f"🚨 {summary_hook}\n\n"
            f"{summary_body}\n\n"
            f"📌 Destaques da reportagem:\n"
            f"{bullets_block}\n\n"
            f"👉 Leia a matéria completa e a análise técnica no portal:\n"
            f"🌐 {portal_domain} (link clicável na bio {self.social_handle})\n"
            f"🔗 Link direto: {article_url}\n\n"
            f"✍️ Análise editorial: Riccardo Malfer | Um Futuro Próximo\n\n"
            f"{ig_tags}"
        )

        tiktok_caption = (
            f"🚨 {summary_hook}\n\n"
            f"{summary_body}\n\n"
            f"👉 Leia a matéria completa no portal {portal_domain} "
            f"(link direto na bio {self.social_handle})\n\n"
            f"{tt_tags}"
        )
        if len(tiktok_caption) > 2000:
            tiktok_caption = tiktok_caption[:1995] + "..."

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
            'bullets': bullets[:3],
            'instagram_caption': instagram_caption,
            'tiktok_caption': tiktok_caption,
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
  "hook_headline": "Manchete-gancho magnética e curta para o topo do vídeo (máximo 68 caracteres, sem emojis, em pt-BR). Envolva entre **asteriscos duplos** apenas 1 ou 2 expressões-chave de maior impacto (2 a 3 palavras cada) para destaque visual verde, ex: O que separa um **protótipo de IA** de um **sistema real** em produção?",
  "subheadline": "Subtítulo complementar direto de 1 linha (máximo 60 caracteres)",
  "narration_script": "Roteiro falado natural em português do Brasil com 44 a 56 palavras (cerca de 18 segundos). Comece direto no fato ou número mais surpreendente nos primeiros 2 segundos (sem saudações), desenvolva a virada prática com ritmo jornalístico ágil e encerre de forma enxuta exatamente com: A análise completa está no link da bio.",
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
    def _ensure_narration_cta(narration: str, fallback_title: str, fallback_excerpt: str) -> str:
        txt = re.sub(r'\s+', ' ', narration or '').strip()
        if len(txt.split()) < 16:
            base = f"{fallback_title}. {fallback_excerpt}".strip()
            txt = base[:310].rsplit(' ', 1)[0].rstrip('.,;: ') + '.'
        # Substitui eventual encerramento longo legado ("no portal Um Futuro Próximo...") por micro-CTA ágil
        txt = re.sub(
            r'Leia a (?:análise|matéria|reportagem) completa no portal Um Futuro Próximo,?\s*com link direto na (?:nossa )?bio\.?',
            'A análise completa está no link da bio.',
            txt,
            flags=re.I,
        ).strip()
        lower = txt.lower()
        if 'bio' not in lower:
            txt = txt.rstrip(' ')
            if not txt.endswith(('.', '!', '?')):
                txt += '.'
            txt += " A análise completa está no link da bio."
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
        if len(words) > 46:
            narration = " ".join(words[:45]).rstrip('.,;: ') + '.'
        narration += " A análise completa está no link da bio."

        bullets = list(existing_bullets[:3])
        for s in sentences[:4]:
            if len(bullets) >= 3:
                break
            short_s = _shorten_bullet(s, max_chars=74)
            if short_s and short_s not in bullets:
                bullets.append(short_s)

        return {
            'hook_headline': title[:74],
            'subheadline': f"Novo destaque em {category_name}",
            'narration_script': narration,
            'bullets': bullets[:3],
            'caption_hook': title,
            'caption_summary': lead,
            'google_flow_prompt': (
                f"Cinematic 9:16 vertical tech news B-roll representing {title}. "
                f"Realistic lighting, gentle camera push-in, modern laboratory and engineering atmosphere, no text."
            ),
        }
