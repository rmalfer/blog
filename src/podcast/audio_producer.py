"""
Produtor de Roteiros Falados em PT-BR (Ollama Gemma 4 Local) e Masterização Broadcast MP3 (Qwen3-TTS 1.7B + FFmpeg).

Melhorias específicas de naturalidade e dicção para Português Brasileiro:
1. Passa `'think': False` ao Ollama `gemma4:12b` (evita esgotamento silencioso de tokens no modo thinking)
   e instrui o modelo com regras de Locução Radiofônica PT-BR: frases curtas (12–20 palavras), vírgulas de
   respiração a cada oração subordinada, parágrafos separados (`\\n\\n`) nas trocas de assunto e zero leitura
   literal de títulos de SEO com dois-pontos.
2. Mantém o roteiro ortográfico limpo para histórico/transcrição, enquanto o `voicebox_worker.py` aplica
   invisivelmente o `ptbr_phonetics.py` (vogais abertas como `manchéte`, `projéto`, `nóva` + pausas prosódicas
   de 310ms/620ms entre frases e parágrafos).
3. Usa por padrão o modelo `Qwen3-TTS-12Hz-1.7B-Base` (já em cache local na GPU) em cadência humana `speed=1.00`.
"""

import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from src.social.voicebox_cloner import synthesize_cloned_voice_wav
from src.podcast.ptbr_phonetics import normalize_prosody_punctuation
from src.podcast.store import strip_html_plain

logger = logging.getLogger(__name__)

PTBR_RADIO_SYSTEM_PROMPT = (
    "Você é Riccardo Malfer, jornalista de tecnologia e apresentador brasileiro do podcast 'Um Futuro Próximo'. "
    "Escreva EXCLUSIVAMENTE para ser OUVIDO em português do Brasil falado natural (locução de rádio e podcast premium, estilo CBN / Loop Matinal / Café da Manhã).\n"
    "REGRAS DE PROSÓDIA E RESPIRAÇÃO PARA TTS:\n"
    "1. Frases curtas e diretas (entre 10 e 20 palavras por frase). Nunca escreva períodos longos sem pontuação.\n"
    "2. Use vírgulas de respiração naturais após adjuntos iniciais ('Na prática,', 'Hoje,', 'No Brasil,', 'Por outro lado,') e entre orações.\n"
    "3. Separe cada mudança de tópico ou raciocínio em parágrafos distintos com uma linha em branco entre eles.\n"
    "4. NUNCA leia títulos de SEO com dois-pontos literalmente; transforme o assunto numa frase conversacional natural.\n"
    "5. PROIBIDO incluir rubricas como [Pausa], [Vinheta], [Música], asteriscos, listas com traços, títulos ou emojis. "
    "Retorne apenas os parágrafos puros da fala do apresentador."
)


def clean_spoken_script_orthographic(raw_text: str) -> str:
    """Limpa formatação visual preservando parágrafos (`\\n\\n`) e pontuação rica de respiração."""
    return normalize_prosody_punctuation(raw_text)


def _call_ollama_script(
    prompt: str,
    ollama_cfg: Dict[str, Any],
    max_tokens: int = 1800,
) -> Optional[str]:
    base_url = (ollama_cfg.get('base_url') or 'http://localhost:11434').rstrip('/')
    model = ollama_cfg.get('model') or 'gemma4:12b'
    try:
        resp = requests.post(
            f"{base_url}/api/generate",
            json={
                'model': model,
                'prompt': prompt,
                'system': PTBR_RADIO_SYSTEM_PROMPT,
                'think': False,
                'stream': False,
                'options': {
                    'temperature': 0.65,
                    'num_predict': max_tokens,
                    'num_ctx': 6144,
                },
            },
            timeout=180,
        )
        if resp.ok:
            out = (resp.json().get('response') or '').strip()
            if len(out) > 120:
                return clean_spoken_script_orthographic(out)
            logger.warning("Ollama retornou resposta curta demais (%d chars).", len(out))
    except Exception as e:
        logger.warning("Ollama indisponível para roteiro de podcast (%s). Usando fallback conversacional.", e)
    return None


def build_trailer_script() -> str:
    raw = (
        "Olá! Aqui é Riccardo Malfer, e este é o podcast oficial do portal Um Futuro Próximo.\n\n"
        "O que hoje parece ficção científica, amanhã já é manchete, e código rodando em produção. "
        "Aqui no programa, nós vamos direto ao que realmente importa na fronteira da inteligência artificial, "
        "dos robôs humanoides, da biotecnologia, da exploração espacial e da engenharia de software moderna. "
        "Sem exageros de marketing, e sem promessas vazias.\n\n"
        "Toda semana, você acompanha dois formatos pensados para caber na sua rotina. "
        "De três em três dias, entra no ar o Radar Um Futuro Próximo, conectando os avanços mais quentes do mercado. "
        "E, nos nossos Dossiês Técnicos, nós mergulhamos fundo na arquitetura real por trás de modelos locais, "
        "agentes autônomos, sensores robóticos e infraestrutura de dados no Brasil.\n\n"
        "Siga o programa agora mesmo no Apple Podcasts ou no Spotify, ative as notificações, "
        "e confira todas as reportagens completas em umfuturoproximo.com.br. "
        "Um grande abraço, e até o próximo episódio!"
    )
    return clean_spoken_script_orthographic(raw)


def build_radar_roundup_script(
    articles: List[Dict[str, Any]],
    episode_number: int,
    ollama_cfg: Dict[str, Any],
) -> Dict[str, str]:
    """Gera título, resumo, show notes HTML e roteiro conversacional PT-BR para episódio Radar (3–4 matérias)."""
    stories_digest = []
    for idx, art in enumerate(articles, 1):
        plain = (art.get('plain_text') or strip_html_plain(art.get('content') or ''))[:1400]
        stories_digest.append(
            f"PAUTA {idx} (Editoria: {art.get('category_name')})\n"
            f"Assunto: {art.get('title')}\n"
            f"Fatos principais: {plain}"
        )

    prompt = (
        f"Escreva o roteiro falado da edição número {episode_number} do 'Radar Um Futuro Próximo', "
        f"apresentado por Riccardo Malfer, comentando estas {len(articles)} notícias recentes:\n\n"
        + "\n\n".join(stories_digest)
        + "\n\nInstruções obrigatórias:\n"
        f"1. Abra no primeiro parágrafo dizendo: 'Olá! Aqui é Riccardo Malfer, e está no ar a edição número {episode_number} do Radar Um Futuro Próximo.' e dê uma frase curta de boas-vindas.\n"
        "2. Dedique um parágrafo separado (com linha em branco entre eles) para cada uma das pautas. "
        "Use transições faladas naturais ('Para começar o giro de hoje,', 'Mudando agora para a engenharia de software,', 'E no campo da robótica física,'), "
        "sem ler o título da matéria como manchete robótica.\n"
        "3. Use frases curtas, com vírgulas claras onde o locutor deve respirar. Explique o impacto prático de cada novidade.\n"
        "4. Extensão alvo: entre 340 e 460 palavras no total.\n"
        "5. Feche em um parágrafo curto convidando o ouvinte a seguir o podcast no Apple Podcasts ou no Spotify e ler os artigos completos em umfuturoproximo.com.br."
    )

    script = _call_ollama_script(prompt, ollama_cfg, max_tokens=1600)
    if not script:
        paragraphs = [
            f"Olá! Aqui é Riccardo Malfer, e está no ar a edição número {episode_number} do Radar Um Futuro Próximo. "
            "Neste giro rápido, nós separamos os avanços mais concretos da semana em inteligência artificial, engenharia e robótica."
        ]
        transitions = [
            "Começando o nosso destaque de hoje,",
            "Passando agora para a nossa segunda análise,",
            "Já no território da robótica física,",
            "E fechando o radar desta edição,",
        ]
        for idx, art in enumerate(articles):
            tr = transitions[min(idx, len(transitions) - 1)]
            clean_topic = art['title'].split(':')[0].strip()
            excerpt = strip_html_plain(art.get('excerpt') or art.get('plain_text', '')[:380])
            paragraphs.append(f"{tr} o assunto é {clean_topic}. {excerpt}")
        paragraphs.append(
            "Os links diretos para todas as reportagens completas estão aqui na descrição do episódio, "
            "e também em umfuturoproximo.com.br. Siga o canal para não perder o próximo giro, e até lá!"
        )
        script = clean_spoken_script_orthographic("\n\n".join(paragraphs))

    short_topics = [a['title'].split(':')[0].strip() for a in articles[:3]]
    ep_title = f"Radar #{episode_number:02d}: " + " • ".join(short_topics)
    if len(ep_title) > 135:
        ep_title = ep_title[:132].rstrip() + "..."

    summary = (
        f"Edição #{episode_number:02d} do Radar Um Futuro Próximo com Riccardo Malfer. "
        "Neste giro comentamos: " + "; ".join(a['title'] for a in articles) + "."
    )

    links_li = "".join(
        f'<li><strong>{a.get("category_name")}:</strong> '
        f'<a href="https://umfuturoproximo.com.br/noticia/{a["slug"]}">{a["title"]}</a></li>'
        for a in articles
    )
    show_notes_html = (
        f"<p>{summary}</p>"
        f"<h3>Reportagens completas comentadas neste episódio:</h3>"
        f"<ul>{links_li}</ul>"
        f"<p>Portal oficial: <a href=\"https://umfuturoproximo.com.br\">umfuturoproximo.com.br</a> • "
        f"Redes sociais: @umfuturoproximonews</p>"
    )

    return {
        'title': ep_title,
        'summary': summary,
        'show_notes_html': show_notes_html,
        'script': script,
    }


def build_article_narration_script(
    article: Dict[str, Any],
    ollama_cfg: Dict[str, Any],
    mode: str = 'audiobook',
) -> str:
    """
    Converte uma matéria do portal em locução fluida em português brasileiro na voz de Riccardo Malfer.
    """
    plain = article.get('plain_text') or strip_html_plain(article.get('content') or '')
    title = article.get('title') or ''
    short_title = title.split(':')[0].strip()

    target_words = "300 a 420 palavras" if mode == 'audiobook' else "460 a 620 palavras"
    intro_rule = (
        f"Abra de forma natural apresentando o tema '{short_title}', dizendo 'Uma análise por Riccardo Malfer, no portal Um Futuro Próximo.'"
        if mode == 'audiobook'
        else f"Abra dizendo: 'Olá! Aqui é Riccardo Malfer, e neste Dossiê Técnico do podcast Um Futuro Próximo, vamos mergulhar em {short_title}.'"
    )

    prompt = (
        f"Transforme a reportagem técnica abaixo em uma narração em áudio natural, conversacional e muito clara em português brasileiro.\n\n"
        f"TÍTULO ORIGINAL: {title}\n"
        f"CONTEÚDO DA MATÉRIA:\n{plain[:5500]}\n\n"
        f"Instruções obrigatórias de locução:\n"
        f"1. {intro_rule}\n"
        f"2. Use frases curtas (10 a 20 palavras), com vírgulas bem posicionadas para pausas naturais de respiração.\n"
        f"3. Divida o texto em 4 a 6 parágrafos separados por linha em branco para criar respiros entre cada bloco de ideia.\n"
        f"4. Preserve os dados técnicos, arquiteturas e recomendações práticas, mas substitua tabelas, comandos brutos ou listas secas por explicações faladas fluidas.\n"
        f"5. Extensão alvo: {target_words}.\n"
        f"6. Retorne SOMENTE a fala pura dividida em parágrafos, sem títulos, sem asteriscos e sem colchetes."
    )

    script = _call_ollama_script(prompt, ollama_cfg, max_tokens=1700)
    if not script:
        words = plain.split()[:380]
        raw = f"{short_title}. Uma análise por Riccardo Malfer, no portal Um Futuro Próximo.\n\n" + " ".join(words)
        script = clean_spoken_script_orthographic(raw)
    return script


def master_podcast_mp3(
    wav_path: Path,
    mp3_dest: Path,
    title: str,
    artist: str = 'Riccardo Malfer',
    album: str = 'Um Futuro Próximo',
    bitrate: str = '128k',
    speed: float = 1.00,
) -> Dict[str, Any]:
    """
    Masteriza WAV em MP3 mono 44.1 kHz no padrão Apple Podcasts & Spotify (-16 LUFS, -1.5 dBTP)
    em velocidade natural 1.00x (preservando as pausas prosódicas reais).
    """
    mp3_dest.parent.mkdir(parents=True, exist_ok=True)
    filters = ['highpass=f=80', 'loudnorm=I=-16:TP=-1.5:LRA=11']
    if speed and abs(speed - 1.0) >= 0.01:
        safe_speed = max(0.90, min(1.15, float(speed)))
        filters.append(f'atempo={safe_speed:.3f}')

    cmd = [
        'ffmpeg', '-y',
        '-i', str(wav_path),
        '-af', ','.join(filters),
        '-ar', '44100',
        '-ac', '1',
        '-c:a', 'libmp3lame',
        '-b:a', bitrate,
        '-id3v2_version', '3',
        '-metadata', f'title={title}',
        '-metadata', f'artist={artist}',
        '-metadata', f'album={album}',
        '-metadata', 'genre=Podcast',
        str(mp3_dest),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg falhou na masterização MP3: {res.stderr[-450:]}")

    duration_sec = probe_audio_duration_sec(mp3_dest)
    size_bytes = mp3_dest.stat().st_size
    return {
        'mp3_path': mp3_dest,
        'bytes': size_bytes,
        'duration_sec': round(duration_sec),
    }


def probe_audio_duration_sec(audio_path: Path) -> float:
    try:
        cmd = [
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            str(audio_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if res.returncode == 0 and res.stdout.strip():
            return max(1.0, float(res.stdout.strip()))
    except Exception:
        pass
    return max(1.0, audio_path.stat().st_size / 16000.0)


def synthesize_and_master_script(
    script_text: str,
    output_mp3: Path,
    title: str,
    social_cfg: Dict[str, Any],
    bitrate: str = '128k',
    speed: float = 1.00,
    timeout_sec: int = 1200,
) -> Dict[str, Any]:
    """
    Sintetiza roteiro longo na voz clonada 'Minha Voz' usando o modelo completo Qwen3-TTS 1.7B
    com pausas prosódicas reais e normalização fonética PT-BR.
    """
    vb_dir = Path(social_cfg.get('voicebox_dir') or r'C:\Projetos\voice')
    profile = social_cfg.get('voicebox_profile') or 'Minha Voz'
    # Para Podcast e Audiobooks sempre prioriza o modelo 1.7B (muito superior em fonética PT-BR)
    model_size = str(social_cfg.get('podcast_voicebox_model_size') or '1.7B')
    language = social_cfg.get('voicebox_language') or 'pt'

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_wav = Path(tmpdir) / 'raw_voice.wav'
        synth_info = synthesize_cloned_voice_wav(
            text=script_text,
            output_wav=tmp_wav,
            voicebox_dir=vb_dir,
            profile=profile,
            model_size=model_size,
            language=language,
            timeout_sec=timeout_sec,
        )
        master_info = master_podcast_mp3(
            wav_path=tmp_wav,
            mp3_dest=output_mp3,
            title=title,
            bitrate=bitrate,
            speed=speed,
        )

    return {
        **master_info,
        'voice_profile': profile,
        'model_size': model_size,
        'synth_seconds': synth_info.get('total_seconds'),
    }
