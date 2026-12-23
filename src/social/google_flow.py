"""
Integração com Google Flow (Labs / Veo Storyboard & Frames-to-Video).

Prepara pacotes prontos de geração para notícias-destaque:
1. Exporta a imagem real da matéria em PNG de alta nitidez para upload no modo 'Frames to Video' do Google Flow.
2. Gera o arquivo Markdown estruturado para o Storyboard Studio / Prompt Direto do Google Flow.
3. Monitora 'data/social/flow_inbox/<slug>.mp4' para envelopar automaticamente vídeos baixados do Google Flow
   com o cabeçalho 'Um Futuro.Próximo', manchete acima, narração neural pt-BR, legendas e CTA pro site.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FLOW_PROMPTS_DIR = BASE_DIR / 'data' / 'social' / 'flow_prompts'
FLOW_INBOX_DIR = BASE_DIR / 'data' / 'social' / 'flow_inbox'


def export_google_flow_pack(
    article: Dict[str, Any],
    script_pkg: Dict[str, Any],
    cover_image_path: Optional[Path] = None,
) -> Dict[str, str]:
    """
    Gera o pacote completo do Google Flow para uma notícia:
    - PNG de referência a partir da imagem real da matéria (para animar imagem real no Flow)
    - Roteiro Markdown em 3 cenas de ~7s (compatível com Storyboard Studio e Text/Image-to-Video)
    - Metadados JSON para automação via Chrome
    """
    FLOW_PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    FLOW_INBOX_DIR.mkdir(parents=True, exist_ok=True)

    slug = script_pkg['slug']
    title = script_pkg['title']
    cat_name = script_pkg['category_name']
    base_prompt = script_pkg['google_flow_prompt']
    bullets = script_pkg.get('bullets', [])

    ref_png_path = None
    if cover_image_path and Path(cover_image_path).exists():
        try:
            img = Image.open(cover_image_path).convert('RGB')
            ref_png_path = FLOW_PROMPTS_DIR / f"{slug}_reference.png"
            img.save(ref_png_path, format='PNG')
        except Exception as e:
            logger.warning("Não foi possível converter imagem de referência para Google Flow: %s", e)

    scene1_focus = bullets[0] if len(bullets) > 0 else title
    scene2_focus = bullets[1] if len(bullets) > 1 else title
    scene3_focus = bullets[2] if len(bullets) > 2 else "Impacto tecnológico global"

    md_content = f"""# {title}

> **Projeto Google Flow — Um Futuro Próximo (`@umfuturoproximonews`)**
> - **Editoria:** {cat_name}
> - **Slug Alvo (salvar MP4 baixado em `data/social/flow_inbox/{slug}.mp4`):** `{slug}.mp4`
> - **Imagem Real de Referência (Frames-to-Video):** `{ref_png_path.name if ref_png_path else 'Usar geração por prompt'}`
> - **Proporção Recomendada:** `9:16 (Vertical)` ou `16:9` (o pipeline Python enquadra automaticamente com título acima!)

---

## ⚡ OPÇÃO A: Animação Rápida de Imagem Real (Frames-to-Video — 8s)

1. No **Google Flow** (`https://labs.google/fx/tools/flow`), crie ou abra o projeto `Um Futuro Próximo`.
2. Selecione **Frames to Video** e envie a imagem `{ref_png_path.name if ref_png_path else 'de capa da matéria'}`.
3. Cole o prompt de movimento abaixo:

```text
{base_prompt} Subtle realistic camera push-in and natural environmental motion, preserving exact subject anatomy, hardware details, and photorealistic editorial lighting. No text or watermarks.
```

---

## 🎬 OPÇÃO B: Storyboard Studio / Sequência de 3 Cenas (~21s)

**Prompt Inicial do Storyboard:**
`Crie uma sequência jornalística futurista realista com 3 cenas sobre: {title}`

### CENA 1: HOOK VISUAL — IMPACTO IMEDIATO (0s - 7s)
- **Descrição Visual & Movimento:** {base_prompt} Close-up cinematográfico com iluminação de alto contraste e reflexos sutis verde-esmeralda (`#00D66C`), câmera avançando suavemente.
- **Contexto Editorial Coberto pela Locução:** {scene1_focus}

### CENA 2: DETALHE TÉCNICO EM AÇÃO (7s - 14s)
- **Descrição Visual & Movimento:** Plano médio mostrando a tecnologia/sistema em operação prática em ambiente de engenharia moderno, profundidade de campo rasa (lente 50mm f/1.8), movimento lateral lento (*parallax*).
- **Contexto Editorial Coberto pela Locução:** {scene2_focus}

### CENA 3: ESCALA GLOBAL & FUTURO PRÓXIMO (14s - 21s)
- **Descrição Visual & Movimento:** Plano aberto elegante revelando a escala industrial/científica do avanço, atmosfera tecnológica limpa e realista, câmera estabilizada recuando suavemente.
- **Contexto Editorial Coberto pela Locução:** {scene3_focus}

---

## 📥 Pós-Download Automático
Salve o vídeo gerado como:
`{FLOW_INBOX_DIR / (slug + '.mp4')}`

E rode:
```bash
python main_social.py generate --slug {slug} --mode flow
# ou para publicar direto no Instagram e TikTok:
python main_social.py run --slug {slug} --mode flow
```
"""

    md_path = FLOW_PROMPTS_DIR / f"{slug}.md"
    md_path.write_text(md_content, encoding='utf-8')

    json_meta = {
        'slug': slug,
        'title': title,
        'category_name': cat_name,
        'reference_image': str(ref_png_path) if ref_png_path else None,
        'expected_inbox_video': str(FLOW_INBOX_DIR / f"{slug}.mp4"),
        'frames_to_video_prompt': (
            f"{base_prompt} Subtle realistic camera push-in and natural environmental motion, "
            f"preserving exact subject details and photorealistic editorial lighting. No text or watermarks."
        ),
        'narration_script': script_pkg.get('narration_script', ''),
    }
    json_path = FLOW_PROMPTS_DIR / f"{slug}.json"
    json_path.write_text(json.dumps(json_meta, ensure_ascii=False, indent=2), encoding='utf-8')

    logger.info("✨ Pacote Google Flow exportado: %s", md_path)
    return {
        'markdown_path': str(md_path),
        'json_path': str(json_path),
        'reference_png': str(ref_png_path) if ref_png_path else '',
        'inbox_target': str(FLOW_INBOX_DIR / f"{slug}.mp4"),
    }
