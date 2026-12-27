"""
Produtor de Roteiros Falados (Ollama Local) e Masterização Broadcast MP3 (Voicebox GPU + FFmpeg).

Responsável por:
1. Otimizar textos jornalísticos para fala natural em Podcast e Audiobook (sem jargões visuais,
   sem HTML, e com adaptação fonética de siglas técnicas em pt-BR para o Qwen3-TTS 'Minha Voz').
2. Sintetizar o áudio com a voz clonada de Riccardo Malfer via Voicebox GPU (.venv_voice_gpu).
3. Masterizar em padrão Apple Podcasts & Spotify (-16 LUFS, True Peak -1.5 dBTP, 44.1 kHz,
   128 kbps mono MP3 com tags ID3v2) e medir duração e bytes exatos.
"""

import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from src.social.voicebox_cloner import synthesize_cloned_voice_wav
from src.podcast.store import strip_html_plain

logger = logging.getLogger(__name__)

# Adaptações fonéticas leves para siglas técnicas em pt-BR no Qwen3-TTS
PHONETIC_REPLACEMENTS = [
    (r'\bumfuturoproximo\.com\.br\b', 'um futuro próximo ponto com ponto b r'),
    (r'\bhttps?://\S+', ''),
    (r'\bLLMs\b', 'L L Ms'),
    (r'\bLLM\b', 'L L M'),
    (r'\bVLAs\b', 'V L As'),
    (r'\bVLA\b', 'V L A'),
    (r'\bGPUs\b', 'G P Us'),
    (r'\bGPU\b', 'G P U'),
    (r'\bCPUs\b', 'C P Us'),
    (r'\bCPU\b', 'C P U'),
    (r'\bAPIs\b', 'A P Is'),
    (r'\bAPI\b', 'A P I'),
    (r'\bMCP\b', 'M C P'),
    (r'\bLGPD\b', 'L G P D'),
    (r'\bNR-12\b', 'N R doze'),
    (r'\bISO 10218\b', 'ISO dez mil duzentos e dezoito'),
    (r'\bRGB-D\b', 'R G B D'),
    (r'\bIMUs\b', 'I M Us'),
    (r'\bIMU\b', 'I M U'),
    (r'\bLiDAR\b', 'Láidar'),
    (r'\bpgvector\b', 'p g vector'),
    (r'\bQ4_K_M\b', 'Q quatro K M'),
    (r'\bFP16\b', 'F P dezesseis'),
    (r'\bGGUF\b', 'G G U F'),
    (r'\bROI\b', 'R O I'),
    (r'\bCTOs\b', 'C T Os'),
    (r'\bCTO\b', 'C T O'),
    (r'\bvs\.\s*', 'versus '),
]


def clean_script_for_tts(raw_text: str) -> str:
    txt = raw_text or ''
    txt = re.sub(r'```[\s\S]*?```', ' ', txt)
    txt = re.sub(r'[*#_`~>|]+', ' ', txt)
    txt = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', txt)
    # Remove rubricas entre colchetes como [Pausa], [Vinheta], [Música]
    txt = re.sub(r'\[[^\]]{1,40}\]', ' ', txt)
    txt = re.sub(r'\((?:pausa|vinheta|música|som)[^)]*\)', ' ', txt, flags=re.IGNORECASE)
    for pattern, repl in PHONETIC_REPLACEMENTS:
        txt = re.sub(pattern, repl, txt)
    txt = re.sub(r'\s+', ' ', txt).strip()
    return txt


def _call_ollama_script(
    prompt: str,
    ollama_cfg: Dict[str, Any],
    max_tokens: int = 1600,
) -> Optional[str]:
    base_url = (ollama_cfg.get('base_url') or 'http://localhost:11434').rstrip('/')
    model = ollama_cfg.get('model') or 'gemma4:12b'
    try:
        resp = requests.post(
            f"{base_url}/api/generate",
            json={
                'model': model,
                'prompt': prompt,
                'system': (
                    "Você é Riccardo Malfer, editor-chefe e apresentador do podcast 'Um Futuro Próximo'. "
                    "Escreva APENAS o texto falado puro para narração em voz alta em português do Brasil, "
                    "com ritmo fluido, analítico, direto e natural. "
                    "PROIBIDO incluir marcações de roteiro, colchetes como [Vinheta] ou [Pausa], asteriscos, "
                    "títulos, bullets ou emojis. Retorne somente os parágrafos que serão lidos pelo narrador."
                ),
                'stream': False,
                'options': {
                    'temperature': 0.65,
                    'num_predict': max_tokens,
                },
            },
            timeout=180,
        )
        if resp.ok:
            out = (resp.json().get('response') or '').strip()
            if len(out) > 120:
                return clean_script_for_tts(out)
    except Exception as e:
        logger.warning("Ollama indisponível para roteiro de podcast (%s). Usando fallback determinístico.", e)
    return None


def build_trailer_script() -> str:
    raw = (
        "Olá! Aqui é Riccardo Malfer, e este é o podcast oficial do portal Um Futuro Próximo. "
        "O que hoje parece ficção científica, amanhã já é manchete e código rodando em produção. "
        "Aqui nós vamos direto ao que realmente importa na fronteira da Inteligência Artificial, "
        "dos robôs humanoides, da biotecnologia e da engenharia de software moderna. "
        "Nada de hype vazio ou promessas genéricas. "
        "A cada semana, você acompanha dois formatos pensados para o seu tempo: "
        "o nosso Radar Um Futuro Próximo, conectando os avanços mais quentes dos últimos dias, "
        "e os nossos Dossiês Técnicos, mergulhando na arquitetura real por trás de modelos locais, "
        "agentes autônomos, sensores robóticos e infraestrutura de dados no Brasil. "
        "Siga o canal agora no Apple Podcasts ou no Spotify, ative as notificações, "
        "e leia todas as reportagens completas em umfuturoproximo.com.br. "
        "Até o próximo episódio!"
    )
    return clean_script_for_tts(raw)


def build_radar_roundup_script(
    articles: List[Dict[str, Any]],
    episode_number: int,
    ollama_cfg: Dict[str, Any],
) -> Dict[str, str]:
    """Gera título, resumo, show notes HTML e roteiro falado otimizado para um episódio Radar (3–4 matérias)."""
    stories_digest = []
    for idx, art in enumerate(articles, 1):
        plain = (art.get('plain_text') or strip_html_plain(art.get('content') or ''))[:1400]
        stories_digest.append(
            f"PAUTA {idx} ({art.get('category_name')}): {art.get('title')}\nResumo/Fatos: {plain}"
        )

    prompt = (
        f"Crie o roteiro falado completo do episódio número {episode_number} do 'Radar Um Futuro Próximo', "
        f"apresentado por Riccardo Malfer, cobrindo estas {len(articles)} reportagens recentes do portal:\n\n"
        + "\n\n".join(stories_digest)
        + "\n\nRegras obrigatórias do roteiro falado:\n"
        "1. Comece com: 'Olá, aqui é Riccardo Malfer, e está no ar o Radar Um Futuro Próximo...'\n"
        "2. Conecte as pautas com transições naturais de rádio/podcast, explicando por que cada avanço importa na prática.\n"
        "3. Tamanho alvo: entre 420 e 580 palavras (cerca de 3 a 4 minutos de áudio dinâmico e denso).\n"
        "4. Encerre convidando o ouvinte a seguir o podcast e conferir os links completos na descrição e em umfuturoproximo.com.br.\n"
        "5. Retorne SOMENTE a fala corrida, sem rubricas, sem asteriscos e sem listas."
    )

    script = _call_ollama_script(prompt, ollama_cfg, max_tokens=1500)
    if not script:
        parts = [
            f"Olá, aqui é Riccardo Malfer, e está no ar a edição número {episode_number} do Radar Um Futuro Próximo, "
            "o nosso giro pelos avanços mais importantes em inteligência artificial, robótica humanoide e tecnologia profunda."
        ]
        transitions = [
            "Abrindo o nosso radar de hoje,",
            "Na nossa segunda pauta,",
            "Avançando para o próximo destaque,",
            "E fechando o giro desta edição,",
        ]
        for idx, art in enumerate(articles):
            tr = transitions[min(idx, len(transitions) - 1)]
            excerpt = strip_html_plain(art.get('excerpt') or art.get('plain_text', '')[:420])
            parts.append(f"{tr} falamos sobre {art.get('title')}. {excerpt}")
        parts.append(
            "Os links diretos para todas as matérias aprofundadas desta edição estão aqui na descrição do episódio "
            "e também no nosso portal, em umfuturoproximo.com.br. Siga o canal para não perder o próximo giro. Até lá!"
        )
        script = clean_script_for_tts(" ".join(parts))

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
    Converte uma matéria do portal em narração fluida na voz de Riccardo Malfer.
    - mode='audiobook': versão para o player 'Ouvir esta Matéria' dentro da página do artigo (~2.5 a 4 min).
    - mode='deep_dive': episódio individual completo para o Podcast (~4 a 6 min).
    """
    plain = article.get('plain_text') or strip_html_plain(article.get('content') or '')
    title = article.get('title') or ''

    target_words = "340 a 460 palavras" if mode == 'audiobook' else "500 a 680 palavras"
    intro_rule = (
        f"Comece apresentando o título da matéria de forma natural e dizendo 'Por Riccardo Malfer, no portal Um Futuro Próximo.'"
        if mode == 'audiobook'
        else f"Comece com 'Olá, aqui é Riccardo Malfer, e neste Dossiê Técnico do podcast Um Futuro Próximo vamos analisar a fundo: {title}.'"
    )

    prompt = (
        f"Adapte a reportagem abaixo para uma narração em áudio extremamente clara, fiel aos dados técnicos e agradável de ouvir.\n\n"
        f"TÍTULO: {title}\n"
        f"TEXTO ORIGINAL:\n{plain[:5500]}\n\n"
        f"Instruções obrigatórias:\n"
        f"1. {intro_rule}\n"
        f"2. Preserve todos os conceitos técnicos, números, arquiteturas e conclusões práticas da matéria, mas transforme listas secas em frases faladas naturais.\n"
        f"3. Extensão alvo: {target_words}.\n"
        f"4. Retorne APENAS o texto corrido que será lido em voz alta, sem markdown, sem títulos e sem colchetes."
    )

    script = _call_ollama_script(prompt, ollama_cfg, max_tokens=1600)
    if not script:
        # Fallback determinístico usando os primeiros parágrafos limpos da própria matéria
        clipped = " ".join(plain.split()[:420])
        raw = f"{title}. Uma análise por Riccardo Malfer, no portal Um Futuro Próximo. {clipped}"
        script = clean_script_for_tts(raw)
    return script


def master_podcast_mp3(
    wav_path: Path,
    mp3_dest: Path,
    title: str,
    artist: str = 'Riccardo Malfer',
    album: str = 'Um Futuro Próximo',
    bitrate: str = '128k',
    speed: float = 1.02,
) -> Dict[str, Any]:
    """
    Masteriza WAV em MP3 mono 44.1 kHz no padrão Apple Podcasts & Spotify (-16 LUFS, -1.5 dBTP)
    com tags ID3v2 e retorna tamanho exato em bytes e duração real em segundos.
    """
    mp3_dest.parent.mkdir(parents=True, exist_ok=True)
    filters = ['highpass=f=80', 'loudnorm=I=-16:TP=-1.5:LRA=11']
    if speed and abs(speed - 1.0) >= 0.01:
        safe_speed = max(0.90, min(1.20, float(speed)))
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
    # Estimativa segura por bitrate 128 kbps (16.000 bytes/s) caso ffprobe falhe
    return max(1.0, audio_path.stat().st_size / 16000.0)


def synthesize_and_master_script(
    script_text: str,
    output_mp3: Path,
    title: str,
    social_cfg: Dict[str, Any],
    bitrate: str = '128k',
    speed: float = 1.02,
    timeout_sec: int = 900,
) -> Dict[str, Any]:
    """Sintetiza um roteiro longo na voz clonada 'Minha Voz' (Voicebox GPU) e masteriza em MP3."""
    vb_dir = Path(social_cfg.get('voicebox_dir') or r'C:\Projetos\voice')
    profile = social_cfg.get('voicebox_profile') or 'Minha Voz'
    model_size = str(social_cfg.get('voicebox_model_size') or '0.6B')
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
