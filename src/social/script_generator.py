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
        if 20 <= len(txt) <= 180:
            cleaned.append(txt[:135].rstrip('.,; ') + '.')
        if len(cleaned) >= 3:
            break
    return cleaned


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

        hook_headline = self._clean_headline(ai_data.get('hook_headline') or title, fallback=title)
        subheadline = (ai_data.get('subheadline') or excerpt[:80]).strip()
        narration = self._ensure_narration_cta(
            ai_data.get('narration_script') or '',
            fallback_title=title,
            fallback_excerpt=excerpt,
        )

        bullets = [b.strip() for b in (ai_data.get('bullets') or []) if isinstance(b, str) and len(b.strip()) > 12][:3]
        if len(bullets) < 3:
            for eb in existing_bullets:
                if eb not in bullets:
                    bullets.append(eb)
                if len(bullets) >= 3:
                    break
        while len(bullets) < 3:
            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', plain_body) if len(s.strip()) > 30]
            candidate = sentences[len(bullets)] if len(sentences) > len(bullets) else excerpt
            bullets.append((candidate[:125].rstrip('.,; ') + '.') if candidate else title)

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
        prompt = f"""Analise a notícia abaixo do portal 'Um Futuro Próximo' e gere um JSON estrito para vídeo curto (Instagram Reels e TikTok).

EDITORIA: {category_name}
TÍTULO ORIGINAL: {title}
RESUMO: {excerpt}
TRECHO DA MATÉRIA:
{plain_body}

Retorne APENAS um objeto JSON válido com exatamente estas chaves:
{{
  "hook_headline": "Título curto e impactante para o topo do vídeo (máximo 78 caracteres, fiel aos fatos, em português do Brasil, sem emojis)",
  "subheadline": "Subtítulo complementar direto de 1 linha (máximo 65 caracteres)",
  "narration_script": "Roteiro falado para locução em português do Brasil com 48 a 65 palavras (cerca de 20 segundos). Comece direto no fato mais impressionante nos primeiros 3 segundos (sem 'olá pessoal'), explique o número ou avanço concreto e finalize exatamente com: Leia a análise completa no portal Um Futuro Próximo, com link direto na nossa bio.",
  "bullets": [
    "Ponto-chave factual 1 em uma frase curta (máximo 110 caracteres)",
    "Ponto-chave factual 2 em uma frase curta (máximo 110 caracteres)",
    "Ponto-chave factual 3 sobre impacto prático (máximo 110 caracteres)"
  ],
  "caption_hook": "Frase de abertura magnética de 1 linha para a legenda da rede social (sem clichês de IA)",
  "caption_summary": "Parágrafo curto de 2 a 3 frases explicando a notícia com clareza jornalística",
  "google_flow_prompt": "Prompt visual cinematográfico em inglês (2 a 3 frases) para animar a cena no Google Flow (Veo) com movimento de câmera sutil e realista, sem texto escrito na cena"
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
        clean = re.sub(r'\s+', ' ', headline or '').strip().strip('"\'')
        if not clean:
            clean = fallback
        if len(clean) > 92:
            cut = clean[:90].rsplit(' ', 1)[0]
            clean = cut.rstrip('.,;:- ')
        return clean

    @staticmethod
    def _ensure_narration_cta(narration: str, fallback_title: str, fallback_excerpt: str) -> str:
        txt = re.sub(r'\s+', ' ', narration or '').strip()
        if len(txt.split()) < 18:
            base = f"{fallback_title}. {fallback_excerpt}".strip()
            txt = base[:360].rsplit(' ', 1)[0].rstrip('.,;: ') + '.'
        lower = txt.lower()
        if 'futuro próximo' not in lower and 'futuro proximo' not in lower and 'bio' not in lower:
            txt = txt.rstrip(' ') + " Leia a matéria completa no portal Um Futuro Próximo, com link direto na nossa bio."
        return txt

    @staticmethod
    def _build_fallback(
        title: str,
        category_name: str,
        excerpt: str,
        plain_body: str,
        existing_bullets: List[str],
    ) -> Dict[str, Any]:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', plain_body) if len(s.strip()) > 35]
        lead = excerpt or (sentences[0] if sentences else title)
        second = sentences[1] if len(sentences) > 1 else ''
        narration = f"{title}. {lead} {second}".strip()
        words = narration.split()
        if len(words) > 52:
            narration = " ".join(words[:50]).rstrip('.,;: ') + '.'
        narration += " Leia a análise completa no portal Um Futuro Próximo, com link direto na nossa bio."

        bullets = list(existing_bullets[:3])
        for s in sentences[:4]:
            if len(bullets) >= 3:
                break
            short_s = s[:115].rstrip('.,;: ') + '.'
            if short_s not in bullets:
                bullets.append(short_s)

        return {
            'hook_headline': title[:86],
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
