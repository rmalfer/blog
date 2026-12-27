"""
Cliente de Voz Clonada Local (Voicebox / Qwen3-TTS) + Alinhamento de Legendas (faster-whisper).

Características:
- 100% local e custo zero de tokens.
- Não exige abrir o editor nem o frontend do Voicebox:
  * Se o backend FastAPI do Voicebox (127.0.0.1:17493) já estiver aberto, aproveita o modelo quente em memória.
  * Se estiver fechado (caso padrão diário), dispara o worker headless 'voicebox_worker.py' no venv do Voicebox
    lendo o perfil salvo (ex.: 'Minha Voz') e o cache de voz em disco.
- Aplica polimento acústico leve via FFmpeg (highpass 80Hz + loudnorm + ajuste opcional de velocidade)
  e gera legendas .srt sincronizadas palavra por palavra usando faster-whisper local (CUDA se disponível).
"""

import json
import logging
import os
import re
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger(__name__)

DEFAULT_VOICEBOX_DIR = Path(r'C:\Projetos\voice')
PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
WORKER_SCRIPT = Path(__file__).resolve().parent / 'voicebox_worker.py'


def list_voicebox_profiles(voicebox_dir: Path = DEFAULT_VOICEBOX_DIR) -> List[Dict[str, Any]]:
    """Lista perfis de voz clonada salvos no banco SQLite do Voicebox (somente leitura)."""
    db_path = Path(voicebox_dir) / 'data' / 'voicebox.db'
    if not db_path.exists():
        return []
    try:
        con = sqlite3.connect(str(db_path))
        con.row_factory = sqlite3.Row
        rows = con.execute(
            """
            SELECT p.id, p.name, p.language, p.voice_type,
                   (SELECT COUNT(*) FROM profile_samples s WHERE s.profile_id = p.id) AS sample_count
            FROM profiles p
            ORDER BY p.created_at ASC
            """
        ).fetchall()
        con.close()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning("Não foi possível consultar perfis do Voicebox: %s", e)
        return []


def resolve_voicebox_venv_python(voicebox_dir: Path = DEFAULT_VOICEBOX_DIR) -> Optional[Path]:
    # Prioridade 1: venv dedicado com PyTorch CUDA (RTX 5070 Ti) no projeto blog (20x mais rápido)
    gpu_venv = PROJECT_DIR / '.venv_voice_gpu' / 'Scripts' / 'python.exe'
    if gpu_venv.exists():
        return gpu_venv

    # Prioridade 2: venv original do projeto Voicebox
    for rel in (
        Path('backend') / 'venv' / 'Scripts' / 'python.exe',
        Path('venv') / 'Scripts' / 'python.exe',
        Path('.venv') / 'Scripts' / 'python.exe',
    ):
        cand = Path(voicebox_dir) / rel
        if cand.exists():
            return cand
    return None


def _try_http_voicebox_generate(
    base_url: str,
    profile_id: str,
    text: str,
    output_wav: Path,
    model_size: str = '1.7B',
    language: str = 'pt',
    timeout_sec: int = 300,
) -> Optional[Dict[str, Any]]:
    """Usa o servidor FastAPI do Voicebox se já estiver ativo na porta local (modelo quente)."""
    base_url = base_url.rstrip('/')
    try:
        h = requests.get(f"{base_url}/health", timeout=1.5)
        if h.status_code != 200:
            return None
    except Exception:
        return None

    logger.info("🎙️ Servidor Voicebox ativo em %s — aproveitando modelo carregado em memória...", base_url)
    t0 = time.perf_counter()
    res = requests.post(
        f"{base_url}/generate",
        json={
            'profile_id': profile_id,
            'text': text,
            'language': language,
            'engine': 'qwen',
            'model_size': model_size,
            'normalize': True,
            'max_chunk_chars': 450,
            'crossfade_ms': 50,
        },
        timeout=30,
    )
    res.raise_for_status()
    gen = res.json()
    gen_id = gen['id']

    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        st_res = requests.get(f"{base_url}/history/{gen_id}", timeout=10)
        if st_res.ok:
            item = st_res.json()
            st = (item.get('status') or '').lower()
            if st == 'completed':
                aud = requests.get(f"{base_url}/audio/{gen_id}", timeout=30)
                aud.raise_for_status()
                output_wav.parent.mkdir(parents=True, exist_ok=True)
                output_wav.write_bytes(aud.content)
                return {
                    'ok': True,
                    'via': 'http_server',
                    'generation_id': gen_id,
                    'duration_seconds': item.get('duration', 0),
                    'total_seconds': round(time.perf_counter() - t0, 2),
                }
            if st == 'failed':
                raise RuntimeError(f"Voicebox HTTP retornou falha: {item.get('error')}")
        time.sleep(1.5)
    raise TimeoutError(f"Timeout aguardando geração Voicebox HTTP ({gen_id})")


def _release_ollama_vram(ollama_base_url: str = 'http://localhost:11434') -> None:
    """Descarrega modelos ativos do Ollama da VRAM antes da síntese TTS na GPU."""
    try:
        ps = requests.get(f"{ollama_base_url.rstrip('/')}/api/ps", timeout=2)
        if ps.status_code != 200:
            return
        for m in ps.json().get('models', []):
            name = m.get('name')
            if name:
                requests.post(
                    f"{ollama_base_url.rstrip('/')}/api/generate",
                    json={'model': name, 'keep_alive': 0},
                    timeout=5,
                )
                logger.info("🧹 Modelo Ollama '%s' descarregado da VRAM para liberar GPU ao TTS.", name)
    except Exception:
        pass


def synthesize_cloned_voice_wav(
    text: str,
    output_wav: Path,
    voicebox_dir: Path = DEFAULT_VOICEBOX_DIR,
    profile: str = 'Minha Voz',
    model_size: str = '1.7B',
    language: str = 'pt',
    seed: Optional[int] = None,
    server_url: str = 'http://127.0.0.1:17493',
    timeout_sec: int = 420,
) -> Dict[str, Any]:
    """
    Gera um arquivo WAV com a voz clonada salva no Voicebox (headless ou servidor quente).
    """
    voicebox_dir = Path(voicebox_dir)
    output_wav = Path(output_wav).resolve()
    # Preserva quebras de parágrafo (\n\n) para pausas prosódicas reais entre tópicos
    clean_text = (text or '').replace('\r\n', '\n').strip()
    clean_text = re.sub(r'[ \t]+', ' ', clean_text)
    clean_text = re.sub(r'\n{3,}', '\n\n', clean_text)
    if not clean_text:
        raise ValueError("Texto vazio para síntese de voz clonada.")

    # Resolve ID do perfil se precisarmos chamar o servidor HTTP
    profiles = list_voicebox_profiles(voicebox_dir)
    matched = next(
        (p for p in profiles if p['id'] == profile or p['name'].lower() == (profile or '').lower()),
        profiles[0] if profiles else None,
    )
    if matched and server_url:
        try:
            http_res = _try_http_voicebox_generate(
                base_url=server_url,
                profile_id=matched['id'],
                text=clean_text,
                output_wav=output_wav,
                model_size=model_size,
                language=language,
                timeout_sec=timeout_sec,
            )
            if http_res:
                return http_res
        except Exception as e:
            logger.warning("Fallback para worker headless após erro no servidor HTTP Voicebox: %s", e)

    venv_python = resolve_voicebox_venv_python(voicebox_dir)
    if not venv_python:
        raise FileNotFoundError(
            f"Python venv do Voicebox não encontrado em {voicebox_dir}\\backend\\venv\\Scripts\\python.exe"
        )

    # Libera VRAM do Ollama antes de carregar o Qwen3-TTS na RTX GPU (evita thrashing WDDM)
    if '.venv_voice_gpu' in str(venv_python):
        _release_ollama_vram()

    with tempfile.NamedTemporaryFile('w', suffix='.txt', encoding='utf-8', delete=False) as tf:
        tf.write(clean_text)
        text_file = Path(tf.name)

    cmd = [
        str(venv_python),
        '-u',
        str(WORKER_SCRIPT),
        '--voicebox-dir', str(voicebox_dir),
        '--profile', profile or 'Minha Voz',
        '--text-file', str(text_file),
        '--output', str(output_wav),
        '--model-size', model_size,
        '--language', language,
    ]
    if seed is not None:
        cmd.extend(['--seed', str(seed)])

    logger.info(
        "🎙️ Sintetizando voz clonada '%s' via Voicebox Qwen3-TTS (%s, headless)...",
        profile, model_size,
    )
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout_sec,
        )
    finally:
        if text_file.exists():
            try:
                text_file.unlink()
            except Exception:
                pass

    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or '')[-800:]
        raise RuntimeError(f"Worker Voicebox falhou (code {proc.returncode}): {err_tail}")

    parsed = None
    for line in (proc.stdout or '').splitlines():
        if line.startswith('VOICEBOX_RESULT_JSON:'):
            parsed = json.loads(line.split('VOICEBOX_RESULT_JSON:', 1)[1])
            break

    if not output_wav.exists() or output_wav.stat().st_size < 2000:
        raise RuntimeError(f"Worker Voicebox não produziu WAV válido em {output_wav}")

    if parsed:
        logger.info(
            "✅ Voz clonada '%s' (%s | %s) gerada: %.1fs de áudio em %.1fs (%s segmentos prosódicos)",
            parsed.get('profile_name'), parsed.get('model_size'), parsed.get('device'),
            parsed.get('duration_seconds', 0), parsed.get('total_seconds', 0),
            parsed.get('segments_count', 1),
        )
        return parsed
    return {'ok': True, 'output_wav': str(output_wav)}


def polish_voice_wav_to_mp3(
    wav_path: Path,
    mp3_dest: Path,
    speed: float = 1.04,
) -> Path:
    """
    Aplica acabamento de estúdio broadcast na narração clonada (remove grave sub-80Hz,
    normaliza loudness para padrão mobile -16 LUFS e aplica leve ritmo para Reels/TikTok).
    """
    mp3_dest.parent.mkdir(parents=True, exist_ok=True)
    filters = ['highpass=f=80', 'loudnorm=I=-16:TP=-1.5:LRA=11']
    if speed and abs(speed - 1.0) >= 0.01:
        safe_speed = max(0.85, min(1.25, float(speed)))
        filters.append(f'atempo={safe_speed:.3f}')

    cmd = [
        'ffmpeg', '-y',
        '-i', str(wav_path),
        '-af', ','.join(filters),
        '-ar', '44100',
        '-ac', '1',
        '-c:a', 'libmp3lame',
        '-b:a', '192k',
        str(mp3_dest),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg falhou no acabamento de voz: {res.stderr[-400:]}")
    return mp3_dest


def extract_word_timestamps_whisper(
    audio_path: Path,
    language: str = 'pt',
    model_name: str = 'base',
    reference_text: str = '',
) -> List[Dict[str, Any]]:
    """
    Extrai timestamps palavra por palavra do áudio com a voz clonada usando faster-whisper local
    (aproveitando CUDA/GPU quando disponível). Quando reference_text é informado, passa-o como
    initial_prompt e alinha a grafia exata do roteiro sobre os timestamps reais da fala,
    evitando erros fonéticos em termos técnicos (ex.: LiDAR, humanoides, pele tátil).
    """
    try:
        from faster_whisper import WhisperModel
        import torch

        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        compute_type = 'float16' if device == 'cuda' else 'int8'
        try:
            model = WhisperModel(model_name, device=device, compute_type=compute_type)
        except Exception:
            model = WhisperModel(model_name, device='cpu', compute_type='int8')

        transcribe_kwargs: Dict[str, Any] = {
            'language': language,
            'word_timestamps': True,
            'vad_filter': True,
        }
        if reference_text:
            transcribe_kwargs['initial_prompt'] = reference_text[:450]

        segments, _ = model.transcribe(str(audio_path), **transcribe_kwargs)
        words: List[Dict[str, Any]] = []
        for seg in segments:
            for w in (seg.words or []):
                txt = (w.word or '').strip()
                if txt:
                    words.append({
                        'start': float(w.start),
                        'end': float(w.end),
                        'text': txt,
                    })
        if words and reference_text:
            words = _align_reference_text_to_whisper_timings(reference_text, words)
        if words:
            logger.info("📝 Legendas sincronizadas via faster-whisper (%s): %d palavras", device, len(words))
        return words
    except Exception as e:
        logger.warning("faster-whisper indisponível para alinhamento fino (%s). Usando alinhamento proporcional.", e)
        return []


def _norm_token(word: str) -> str:
    import unicodedata
    w = unicodedata.normalize('NFD', word.lower())
    w = ''.join(ch for ch in w if unicodedata.category(ch) != 'Mn')
    return re.sub(r'[^a-z0-9]', '', w)


def _align_reference_text_to_whisper_timings(
    reference_text: str,
    whisper_words: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Preserva os timestamps reais de fala detectados pelo Whisper, substituindo a grafia
    pelas palavras exatas do roteiro original (via SequenceMatcher) para zero erros ortográficos.
    """
    from difflib import SequenceMatcher

    ref_tokens = [w for w in reference_text.split() if w.strip()]
    if not ref_tokens or not whisper_words:
        return whisper_words

    ref_norm = [_norm_token(w) for w in ref_tokens]
    wh_norm = [_norm_token(w['text']) for w in whisper_words]

    matcher = SequenceMatcher(None, ref_norm, wh_norm, autojunk=False)
    aligned: List[Dict[str, Any]] = []
    last_end = 0.0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        ref_slice = ref_tokens[i1:i2]
        if not ref_slice:
            continue

        if tag == 'equal':
            for offset, rw in enumerate(ref_slice):
                ww = whisper_words[j1 + offset]
                st = max(last_end, ww['start'])
                en = max(st + 0.08, ww['end'])
                aligned.append({'start': st, 'end': en, 'text': rw})
                last_end = en
        else:
            if j1 < j2:
                span_start = max(last_end, whisper_words[j1]['start'])
                span_end = max(span_start + 0.15, whisper_words[j2 - 1]['end'])
            else:
                next_start = whisper_words[j1]['start'] if j1 < len(whisper_words) else (last_end + 0.35 * len(ref_slice))
                span_start = last_end
                span_end = max(span_start + 0.12 * len(ref_slice), next_start)

            total_chars = max(1, sum(len(w) for w in ref_slice))
            cursor = span_start
            span = max(0.12 * len(ref_slice), span_end - span_start)
            for rw in ref_slice:
                wdur = span * (len(rw) / total_chars)
                aligned.append({'start': cursor, 'end': cursor + wdur, 'text': rw})
                cursor += wdur
            last_end = cursor

    return aligned
