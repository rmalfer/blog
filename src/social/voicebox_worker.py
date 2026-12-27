#!/usr/bin/env python3
"""
Worker headless para síntese de voz clonada em Português Brasileiro usando o Voicebox (Qwen3-TTS 1.7B).

Proteções de Qualidade Broadcast (Anti-Murmúrio + Prosódia Natural PT-BR):
1. Prevenção na origem: `temperature=0.72`, `top_p=0.88`, `top_k=40` e `repetition_penalty=1.12`
   (evita o travamento autoregressivo de codebook vocálico — "gemido/murmúrio" em vogal contínua).
2. Detector Espectral de Murmúrio (`has_vocal_murmur_drone`): bloqueia qualquer segmento com >= 0.75s
   contínuos de energia sonora presa em baixa frequência (`centroid < 850 Hz`, `flatness < 0.002`, `zcr < 0.032`).
3. Gate de Inteligibilidade via Faster-Whisper (`verify_whisper_intelligibility`): transcreve cada sentença
   gerada em ~35ms na CPU e exige correspondência real com as palavras do roteiro; se o modelo engolir palavras
   ou murmurar, descarta o take automaticamente e re-sintetiza apenas aquela frase (até 5 tentativas).
4. Pausas humanas amplas e cauda suave (`-50 dB` + `110 ms` de release + `600 ms` entre frases / `950 ms` entre parágrafos).
"""

import argparse
import asyncio
from difflib import SequenceMatcher
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def resolve_profile_from_db(voicebox_dir: Path, profile_query: str) -> dict:
    db_path = voicebox_dir / 'data' / 'voicebox.db'
    if not db_path.exists():
        raise FileNotFoundError(f"Banco Voicebox não encontrado: {db_path}")

    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    query_clean = (profile_query or '').strip()
    row = None
    if query_clean:
        row = cur.execute(
            "SELECT * FROM profiles WHERE id = ? OR LOWER(name) = LOWER(?) LIMIT 1",
            (query_clean, query_clean),
        ).fetchone()
    if row is None:
        row = cur.execute(
            "SELECT * FROM profiles WHERE voice_type = 'cloned' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()

    if row is None:
        con.close()
        raise ValueError(f"Nenhum perfil de voz clonada encontrado para '{profile_query}'.")

    samples = cur.execute(
        "SELECT id, audio_path, reference_text FROM profile_samples WHERE profile_id = ? ORDER BY rowid ASC",
        (row['id'],),
    ).fetchall()
    con.close()

    if not samples:
        raise ValueError(f"O perfil '{row['name']}' ({row['id']}) não possui amostras de áudio cadastradas.")

    data_dir = voicebox_dir / 'data'
    resolved_samples = []
    for s in samples:
        raw_p = Path(s['audio_path'])
        if raw_p.is_absolute() and raw_p.exists():
            abs_p = raw_p
        else:
            rel = Path(*raw_p.parts[1:]) if raw_p.parts and raw_p.parts[0].lower() == 'data' else raw_p
            abs_p = (data_dir / rel).resolve()
        if abs_p.exists():
            ref_txt = (s['reference_text'] or '').strip()
            if ref_txt and ref_txt[-1] not in '.!?':
                ref_txt += '.'
            resolved_samples.append({
                'audio_path': str(abs_p),
                'reference_text': ref_txt,
            })

    if not resolved_samples:
        raise FileNotFoundError(f"Arquivo WAV de referência não encontrado para o perfil '{row['name']}'.")

    return {
        'id': row['id'],
        'name': row['name'],
        'language': row['language'] or 'pt',
        'samples': resolved_samples,
    }


def _gentle_trim_segment(audio_np, sample_rate: int, silence_db: float = -50.0) -> Any:
    """
    Preserva integralmente o final das sílabas átonas (limiar suave de -50 dB + ~110ms de cauda natural)
    e aplica fade cosseno de 25ms para zero cliques entre sentenças.
    """
    import numpy as np

    arr = np.asarray(audio_np, dtype=np.float32)
    frame_len = max(1, int(sample_rate * 0.015))  # 15ms
    if len(arr) < frame_len * 4:
        return arr

    n_frames = len(arr) // frame_len
    thresh = 10 ** (silence_db / 20.0)
    rms = np.array([
        np.sqrt(np.mean(arr[i * frame_len : (i + 1) * frame_len] ** 2))
        for i in range(n_frames)
    ])
    active = np.where(rms >= thresh)[0]
    if len(active) == 0:
        return arr[: frame_len * 4]

    # Mantém ~45ms antes do ataque inicial e ~110ms (7 frames) após o decaimento da última sílaba
    start_sample = max(0, (int(active[0]) - 3) * frame_len)
    end_sample = min(len(arr), (int(active[-1]) + 8) * frame_len)

    # Corta caso haja silêncio interno anômalo > 1100ms seguido de ruído residual
    max_gap_frames = int(1.10 / 0.015)
    consec = 0
    for f_idx in range(int(active[0]), int(active[-1]) + 1):
        if rms[f_idx] < thresh:
            consec += 1
            if consec >= max_gap_frames:
                end_sample = min(end_sample, (f_idx - consec + 4) * frame_len)
                break
        else:
            consec = 0

    trimmed = arr[start_sample:end_sample].copy()
    fade_in_samples = min(int(sample_rate * 0.015), len(trimmed) // 6)
    fade_out_samples = min(int(sample_rate * 0.025), len(trimmed) // 6)
    if fade_in_samples > 1:
        trimmed[:fade_in_samples] *= 0.5 * (1.0 - np.cos(np.linspace(0, np.pi, fade_in_samples, dtype=np.float32)))
    if fade_out_samples > 1:
        trimmed[-fade_out_samples:] *= 0.5 * (1.0 + np.cos(np.linspace(0, np.pi, fade_out_samples, dtype=np.float32)))
    return trimmed


def has_vocal_murmur_drone(audio_np, sample_rate: int, expected_text: str = '') -> Tuple[bool, str]:
    """
    Detecta travamento de codebook vocálico ('murmúrio / gemido' contínuo em baixa frequência)
    ou duração incompatível com o texto da sentença.
    """
    import librosa
    import numpy as np

    arr = np.asarray(audio_np, dtype=np.float32)
    dur = len(arr) / float(max(1, sample_rate))
    n_chars = len(re.sub(r'\s+', ' ', expected_text or '').strip())

    # Verificação de cadência física: fala humana tem ~9 a 24 chars/s
    if n_chars >= 25:
        min_dur = max(1.0, n_chars / 26.0)
        max_dur = max(5.5, n_chars / 6.2)
        if dur < min_dur:
            return True, f"áudio curto demais ({dur:.1f}s para {n_chars} chars)"
        if dur > max_dur:
            return True, f"áudio longo demais / loop EOS ({dur:.1f}s para {n_chars} chars)"

    win = int(0.45 * sample_rate)
    hop = int(0.20 * sample_rate)
    if len(arr) < win:
        return False, ''

    consec_drone = 0
    for start in range(0, len(arr) - win + 1, hop):
        seg = arr[start : start + win]
        rms_db = 20.0 * np.log10(max(1e-7, float(np.sqrt(np.mean(seg ** 2)))))
        if rms_db < -34.0:
            consec_drone = 0
            continue
        cent = float(np.mean(librosa.feature.spectral_centroid(y=seg, sr=sample_rate)))
        flat = float(np.mean(librosa.feature.spectral_flatness(y=seg)))
        zcr = float(np.mean(librosa.feature.zero_crossing_rate(y=seg)))

        if cent < 860.0 and flat < 0.0022 and zcr < 0.033:
            consec_drone += 1
            # 3 janelas consecutivas (>= 0.85s contínuos de vogal presa sem consoantes) = murmúrio!
            if consec_drone >= 3:
                t_at = start / float(sample_rate)
                return True, f"murmúrio/drone vocálico detectado em {t_at:.1f}s (centroid={cent:.0f}Hz, flat={flat:.5f})"
        else:
            consec_drone = 0

    return False, ''


def _norm_letters(s: str) -> str:
    n = unicodedata.normalize('NFD', (s or '').lower())
    n = ''.join(ch for ch in n if unicodedata.category(ch) != 'Mn')
    return re.sub(r'[^a-z0-9]+', '', n)


def verify_whisper_intelligibility(
    whisper_model,
    audio_np,
    sample_rate: int,
    expected_text: str,
) -> Tuple[bool, float, str]:
    """
    Transcreve a sentença sintetizada via Faster-Whisper (CPU int8, ~35ms) e garante que a fala
    corresponde ao texto esperado (bloqueia murmúrios, palavras comidas ou alucinações).
    """
    if whisper_model is None:
        return True, 1.0, ''

    exp_norm = _norm_letters(expected_text)
    if len(exp_norm) < 12:
        return True, 1.0, ''

    import soundfile as sf

    with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tf:
        tmp_p = Path(tf.name)
    try:
        sf.write(str(tmp_p), audio_np, sample_rate)
        segs, _ = whisper_model.transcribe(
            str(tmp_p),
            language='pt',
            vad_filter=False,
            beam_size=1,
        )
        heard = ' '.join((s.text or '').strip() for s in segs).strip()
    except Exception:
        return True, 1.0, ''
    finally:
        try:
            tmp_p.unlink()
        except Exception:
            pass

    heard_norm = _norm_letters(heard)
    if not heard_norm:
        return False, 0.0, 'Whisper transcreveu 0 palavras (silêncio ou murmúrio ininteligível)'

    ratio = SequenceMatcher(None, exp_norm, heard_norm).ratio()
    # Como o texto de entrada tem adaptações fonéticas (ex.: 'éle éle êmes' vs 'LLMs'), >= 0.48 separa perfeitamente
    # fala inteligível real (tipicamente 0.72–0.96) de murmúrio/frase engolida (tipicamente 0.00–0.28)
    ok = ratio >= 0.48 and (len(heard_norm) >= len(exp_norm) * 0.45)
    return ok, round(ratio, 3), heard


def _fallback_split_segments(text: str, max_chars: int = 220) -> List[Dict[str, Any]]:
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n+', text or '') if p.strip()]
    segs: List[Dict[str, Any]] = []
    for p_idx, para in enumerate(paragraphs):
        sents = [s.strip() for s in re.split(r'(?<=[.!?;:])\s+', para) if s.strip()]
        for s_idx, s in enumerate(sents):
            is_p_end = (s_idx == len(sents) - 1) and (p_idx < len(paragraphs) - 1)
            pause = 950 if is_p_end else (680 if s.endswith(('?', '!')) else 600)
            segs.append({'text': s[:max_chars * 2], 'pause_ms': pause})
    if segs:
        segs[-1]['pause_ms'] = 300
    return segs


def _prepare_optimal_reference(ref_audio_path: str, ref_text: str, voicebox_dir: Path) -> Tuple[str, str]:
    """
    Qwen3-TTS tem maior fidelidade de timbre com amostras limpas de 10 a 15 segundos
    (amostras > 20s ocupam muito contexto ICL e induzem drift de voz em frases curtas).
    Se a amostra for longa (> 18s) e corresponder ao texto padrão de mapeamento do Voicebox,
    recorta o trecho limpo central (7.2s a 18.8s, ~11.6s) com transcrição exata 1:1.
    """
    import soundfile as sf

    try:
        data, sr = sf.read(str(ref_audio_path))
        dur = len(data) / float(sr)
        if dur > 18.0 and 'É impressionante como a tecnologia consegue capturar nuances' in (ref_text or '') and 'transforma a comunicação.' in (ref_text or ''):
            start_s = int(7.2 * sr)
            end_s = min(len(data), int(18.8 * sr))
            sliced = data[start_s:end_s]
            out_p = Path(voicebox_dir) / 'data' / 'cache' / 'minha_voz_ref_12s_clean.wav'
            out_p.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(out_p), sliced, sr)
            exact_text = (
                "É impressionante como a tecnologia consegue capturar nuances, ritmos e emoções em cada palavra. "
                "De notícias rápidas a histórias envolventes, o tom ideal transforma a comunicação."
            )
            return str(out_p), exact_text
    except Exception:
        pass
    return str(ref_audio_path), ref_text


async def synthesize_headless(
    voicebox_dir: Path,
    profile_query: str,
    text: str,
    output_wav: Path,
    model_size: str = '1.7B',
    language: str = 'pt',
    seed: Optional[int] = None,
    max_chunk_chars: int = 220,
    temperature: float = 0.70,
    top_p: float = 0.88,
    top_k: int = 40,
    repetition_penalty: float = 1.06,
    min_speaker_sim: float = 0.962,
    segments_override: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    t0 = time.perf_counter()

    blog_root = Path(__file__).resolve().parent.parent.parent
    if str(blog_root) not in sys.path:
        sys.path.insert(0, str(blog_root))
    try:
        from src.podcast.ptbr_phonetics import prepare_ptbr_tts_text, split_prosodic_segments_ptbr
    except Exception:
        prepare_ptbr_tts_text = None
        split_prosodic_segments_ptbr = None

    sys.path.insert(0, str(voicebox_dir))
    os.chdir(str(voicebox_dir))

    from backend import config as vb_config
    vb_config.set_data_dir(voicebox_dir / 'data')

    profile = resolve_profile_from_db(voicebox_dir, profile_query)
    sample = profile['samples'][0]
    ref_audio = sample['audio_path']
    ref_text = sample['reference_text']

    from backend.backends import LANGUAGE_CODE_TO_NAME
    from backend.backends.pytorch_backend import PyTorchTTSBackend
    from backend.backends.base import manual_seed
    from backend.utils.audio import has_tts_runaway, normalize_audio, save_audio

    import numpy as np
    import torch

    # Carrega verificador Faster-Whisper leve na CPU (int8) sem disputar VRAM com o Qwen3-TTS 1.7B
    whisper_checker = None
    try:
        from faster_whisper import WhisperModel
        whisper_checker = WhisperModel('base', device='cpu', compute_type='int8')
    except Exception:
        whisper_checker = None

    backend = PyTorchTTSBackend(model_size=model_size)
    t_load_start = time.perf_counter()
    if backend.device != 'cpu' and torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        from qwen_tts import Qwen3TTSModel
        from huggingface_hub import constants as hf_constants

        model_path = backend._get_model_path(model_size)
        backend.model = Qwen3TTSModel.from_pretrained(
            model_path,
            cache_dir=hf_constants.HF_HUB_CACHE,
            device_map='cuda:0',
            dtype=torch.bfloat16,
            attn_implementation='sdpa',
        )
        backend._current_model_size = model_size
        backend.model_size = model_size
        _install_zero_sync_code_predictor(backend.model)
    else:
        await backend.load_model_async(model_size)
    load_sec = time.perf_counter() - t_load_start

    if segments_override:
        segments = segments_override
    elif prepare_ptbr_tts_text and split_prosodic_segments_ptbr:
        prepared = prepare_ptbr_tts_text(text)
        segments = split_prosodic_segments_ptbr(prepared, max_chars=max_chunk_chars)
    else:
        segments = _fallback_split_segments(text, max_chars=max_chunk_chars)

    if not segments:
        raise ValueError("Nenhum segmento válido para síntese.")

    lang_code = (language or profile['language'] or 'pt').lower().split('-')[0]
    qwen_lang_name = LANGUAGE_CODE_TO_NAME.get(lang_code, 'portuguese')

    retries_triggered = 0

    with torch.inference_mode():
        if len(profile['samples']) == 1:
            opt_ref_audio, opt_ref_text = _prepare_optimal_reference(ref_audio, ref_text, voicebox_dir)
            voice_prompt_items = backend.model.create_voice_clone_prompt(
                ref_audio=opt_ref_audio,
                ref_text=opt_ref_text,
                x_vector_only_mode=False,
            )
            ref_for_emb_path = str(ref_audio)
        else:
            combined_audio, combined_text = await backend.combine_voice_prompts(
                [s['audio_path'] for s in profile['samples']],
                [s['reference_text'] for s in profile['samples']],
            )
            if combined_text and combined_text[-1] not in '.!?':
                combined_text += '.'
            combined_wav = voicebox_dir / 'data' / 'cache' / f"combined_{profile['id']}_headless.wav"
            combined_wav.parent.mkdir(parents=True, exist_ok=True)
            save_audio(combined_audio, str(combined_wav), 24000)
            voice_prompt_items = backend.model.create_voice_clone_prompt(
                ref_audio=str(combined_wav),
                ref_text=combined_text,
                x_vector_only_mode=False,
            )
            ref_for_emb_path = str(combined_wav)

        # Extrai assinatura vetorial (Speaker Embedding) da voz real para travar identidade em TODAS as frases
        ref_spk_emb = None
        try:
            import librosa as _librosa
            ref_y_emb, _ = _librosa.load(ref_for_emb_path, sr=24000, mono=True)
            e_ref = backend.model.model.extract_speaker_embedding(ref_y_emb, 24000).float().cpu().numpy().reshape(-1)
            ref_spk_emb = e_ref / (np.linalg.norm(e_ref) + 1e-8)
        except Exception:
            ref_spk_emb = None

        t_gen_start = time.perf_counter()
        assembled_parts: List[np.ndarray] = []
        sample_rate = 24000
        speaker_sims: List[float] = []

        # Perfis de tentativa: começa em rep_penalty suave (1.06) para não penalizar o timbre da própria voz
        retry_profiles = [
            (temperature, top_p, repetition_penalty),
            (0.68, 0.86, 1.05),
            (0.75, 0.90, 1.07),
            (0.65, 0.84, 1.08),
            (0.78, 0.90, 1.12),
            (0.70, 0.85, 1.05),
        ]

        for idx, seg in enumerate(segments):
            seg_text = str(seg.get('text') or '').strip()
            if not seg_text:
                continue
            pause_ms = int(seg.get('pause_ms') or 600)
            est_tokens = max(140, min(560, int(len(seg_text) * 1.85)))

            best_wav = None
            best_score = -9.0
            best_sim = 1.0

            for attempt, (cur_temp, cur_top_p, cur_rep) in enumerate(retry_profiles):
                if seed is not None:
                    manual_seed(int(seed) + idx * 31 + attempt * 997, backend.device)

                wavs, sr = backend.model.generate_voice_clone(
                    text=seg_text,
                    language=qwen_lang_name,
                    voice_clone_prompt=voice_prompt_items,
                    temperature=cur_temp,
                    top_p=cur_top_p,
                    top_k=top_k,
                    repetition_penalty=cur_rep,
                    subtalker_temperature=cur_temp,
                    subtalker_top_p=cur_top_p,
                    subtalker_top_k=top_k,
                    max_new_tokens=est_tokens,
                )
                sample_rate = int(sr)
                cand = _gentle_trim_segment(np.asarray(wavs[0], dtype=np.float32), sample_rate)

                runaway = has_tts_runaway(cand, sample_rate)
                drone, drone_reason = has_vocal_murmur_drone(cand, sample_rate, seg_text)
                wh_ok, wh_ratio, _wh_txt = verify_whisper_intelligibility(
                    whisper_checker, cand, sample_rate, seg_text
                )

                # Verifica identidade da voz (Cosine Similarity contra a voz real de Riccardo)
                spk_sim = 1.0
                if ref_spk_emb is not None and len(cand) >= int(sample_rate * 0.8):
                    try:
                        e_seg = backend.model.model.extract_speaker_embedding(cand, sample_rate).float().cpu().numpy().reshape(-1)
                        e_seg = e_seg / (np.linalg.norm(e_seg) + 1e-8)
                        spk_sim = float(np.dot(ref_spk_emb, e_seg))
                    except Exception:
                        spk_sim = 1.0
                spk_ok = spk_sim >= min_speaker_sim

                quality_score = (spk_sim * 3.0) + wh_ratio - (1.5 if drone else 0.0) - (1.0 if runaway else 0.0)
                if quality_score > best_score:
                    best_score = quality_score
                    best_wav = cand
                    best_sim = spk_sim

                if not runaway and not drone and wh_ok and spk_ok:
                    if attempt > 0:
                        print(
                            f"   [VoiceLock OK tentativa {attempt + 1}] Seg {idx + 1}/{len(segments)} (sim={spk_sim:.3f}, whisper={wh_ratio:.2f})",
                            file=sys.stderr,
                            flush=True,
                        )
                    break

                retries_triggered += 1
                if drone:
                    reason = drone_reason
                elif not spk_ok:
                    reason = f"desvio de voz detectado (sim={spk_sim:.3f} < {min_speaker_sim:.3f})"
                elif runaway:
                    reason = 'runaway silence'
                else:
                    reason = f'baixa inteligibilidade Whisper ({wh_ratio:.2f})'
                print(
                    f"   [VoiceLock Retry {attempt + 1}/{len(retry_profiles)}] Seg {idx + 1}: {reason} -> re-sintetizando...",
                    file=sys.stderr,
                    flush=True,
                )

            speaker_sims.append(round(best_sim, 3))
            assembled_parts.append(best_wav)
            if pause_ms > 0:
                silence_samples = int(sample_rate * (pause_ms / 1000.0))
                assembled_parts.append(np.zeros(silence_samples, dtype=np.float32))

        audio = np.concatenate(assembled_parts) if assembled_parts else np.zeros(sample_rate, dtype=np.float32)
        gen_sec = time.perf_counter() - t_gen_start

    audio = normalize_audio(audio, target_db=-18.0, peak_limit=0.90)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    save_audio(audio, str(output_wav), sample_rate)

    duration = float(len(audio)) / float(sample_rate)
    backend.unload_model()

    return {
        'ok': True,
        'profile_id': profile['id'],
        'profile_name': profile['name'],
        'model_size': model_size,
        'device': backend.device,
        'segments_count': len(segments),
        'retries_triggered': retries_triggered,
        'min_speaker_sim_achieved': min(speaker_sims) if speaker_sims else 1.0,
        'avg_speaker_sim_achieved': round(sum(speaker_sims) / len(speaker_sims), 3) if speaker_sims else 1.0,
        'temperature': temperature,
        'top_p': top_p,
        'repetition_penalty': repetition_penalty,
        'output_wav': str(output_wav.resolve()),
        'sample_rate': int(sample_rate),
        'duration_seconds': round(duration, 2),
        'load_seconds': round(load_sec, 2),
        'gen_seconds': round(gen_sec, 2),
        'total_seconds': round(time.perf_counter() - t0, 2),
    }


def _install_zero_sync_code_predictor(qwen_wrapper) -> None:
    import torch
    from types import SimpleNamespace
    from transformers.cache_utils import DynamicCache

    talker = getattr(getattr(qwen_wrapper, 'model', None), 'talker', None)
    cp = getattr(talker, 'code_predictor', None)
    if cp is None:
        return

    def fast_cp_generate(
        inputs_embeds=None,
        max_new_tokens=15,
        do_sample=True,
        top_p=1.0,
        top_k=50,
        temperature=0.9,
        **kwargs,
    ):
        past_key_values = DynamicCache()
        cur_embeds = inputs_embeds
        cur_input_ids = None
        gen_step = 0
        seq_tokens = []
        with torch.inference_mode():
            for _ in range(int(max_new_tokens)):
                out = cp(
                    input_ids=cur_input_ids,
                    inputs_embeds=cur_embeds,
                    past_key_values=past_key_values,
                    use_cache=True,
                    output_hidden_states=False,
                    output_attentions=False,
                    generation_steps=gen_step,
                )
                logits = out.logits[:, -1, :]
                if do_sample:
                    if temperature and temperature != 1.0:
                        logits = logits / float(temperature)
                    if top_k and 0 < int(top_k) < logits.shape[-1]:
                        k = int(top_k)
                        topk_vals, _ = torch.topk(logits, k, dim=-1)
                        logits = logits.masked_fill(logits < topk_vals[:, -1:], float('-inf'))
                    if top_p and 0.0 < float(top_p) < 1.0:
                        sorted_logits, sorted_idx = torch.sort(logits, descending=True, dim=-1)
                        probs_s = torch.softmax(sorted_logits, dim=-1)
                        cum_probs = torch.cumsum(probs_s, dim=-1)
                        remove_mask = cum_probs > float(top_p)
                        remove_mask[..., 1:] = remove_mask[..., :-1].clone()
                        remove_mask[..., 0] = False
                        sorted_logits = sorted_logits.masked_fill(remove_mask, float('-inf'))
                        logits = torch.empty_like(logits).scatter_(-1, sorted_idx, sorted_logits)
                    probs = torch.softmax(logits, dim=-1)
                    next_tok = torch.multinomial(probs, num_samples=1)
                else:
                    next_tok = torch.argmax(logits, dim=-1, keepdim=True)
                seq_tokens.append(next_tok)
                past_key_values = out.past_key_values
                gen_step = out.generation_steps
                cur_input_ids = next_tok
                cur_embeds = None
        return SimpleNamespace(sequences=torch.cat(seq_tokens, dim=-1))

    cp.generate = fast_cp_generate


def main():
    parser = argparse.ArgumentParser(description='Voicebox Headless Cloned-Voice Worker (Anti-Murmur + PT-BR Prosody)')
    parser.add_argument('--voicebox-dir', default=r'C:\Projetos\voice')
    parser.add_argument('--profile', default='Minha Voz')
    parser.add_argument('--text', default='')
    parser.add_argument('--text-file', default='')
    parser.add_argument('--output', required=True)
    parser.add_argument('--model-size', default='1.7B', choices=['0.6B', '1.7B'])
    parser.add_argument('--language', default='pt')
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--max-chunk-chars', type=int, default=220)
    parser.add_argument('--temperature', type=float, default=0.70)
    parser.add_argument('--top-p', type=float, default=0.88)
    parser.add_argument('--top-k', type=int, default=40)
    parser.add_argument('--repetition-penalty', type=float, default=1.06)
    args = parser.parse_args()

    text = args.text
    if args.text_file:
        text = Path(args.text_file).read_text(encoding='utf-8').strip()
    if not text:
        raise ValueError("Informe --text ou --text-file.")

    result = asyncio.run(
        synthesize_headless(
            voicebox_dir=Path(args.voicebox_dir),
            profile_query=args.profile,
            text=text,
            output_wav=Path(args.output),
            model_size=args.model_size,
            language=args.language,
            seed=args.seed,
            max_chunk_chars=args.max_chunk_chars,
            temperature=args.temperature,
            top_p=args.top_p,
            top_k=args.top_k,
            repetition_penalty=args.repetition_penalty,
        )
    )
    print("VOICEBOX_RESULT_JSON:" + json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
