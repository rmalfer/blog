#!/usr/bin/env python3
"""
Worker headless para síntese de voz clonada usando o projeto Voicebox (C:\\Projetos\\voice).

Executado diretamente pelo Python do venv do Voicebox (C:\\Projetos\\voice\\backend\\venv\\Scripts\\python.exe),
sem abrir servidor HTTP, frontend ou editor de áudio. Reutiliza o banco SQLite de perfis,
as amostras gravadas e o cache de prompts (.prompt) do Voicebox.
"""

import argparse
import asyncio
import json
import os
import sqlite3
import sys
import time
from pathlib import Path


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
            resolved_samples.append({
                'audio_path': str(abs_p),
                'reference_text': (s['reference_text'] or '').strip(),
            })

    if not resolved_samples:
        raise FileNotFoundError(f"Arquivo WAV de referência não encontrado para o perfil '{row['name']}'.")

    return {
        'id': row['id'],
        'name': row['name'],
        'language': row['language'] or 'pt',
        'samples': resolved_samples,
    }


async def synthesize_headless(
    voicebox_dir: Path,
    profile_query: str,
    text: str,
    output_wav: Path,
    model_size: str = '1.7B',
    language: str = 'pt',
    seed: int | None = None,
    max_chunk_chars: int = 450,
    crossfade_ms: int = 50,
) -> dict:
    t0 = time.perf_counter()

    # Garante importação do pacote backend do Voicebox e diretório de dados correto
    sys.path.insert(0, str(voicebox_dir))
    os.chdir(str(voicebox_dir))

    from backend import config as vb_config
    vb_config.set_data_dir(voicebox_dir / 'data')

    profile = resolve_profile_from_db(voicebox_dir, profile_query)
    sample = profile['samples'][0]
    ref_audio = sample['audio_path']
    ref_text = sample['reference_text']

    from backend.backends.pytorch_backend import PyTorchTTSBackend
    from backend.utils.audio import has_tts_runaway, normalize_audio, save_audio, trim_tts_output
    from backend.utils.chunked_tts import generate_chunked

    import torch
    from types import SimpleNamespace

    backend = PyTorchTTSBackend(model_size=model_size)
    t_load_start = time.perf_counter()
    if backend.device != 'cpu' and torch.cuda.is_available():
        # Carregamento otimizado para GPU CUDA (SDPA + TF32 + zero-sync code_predictor)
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

    # Usa o mesmo cache de voice prompt em disco do Voicebox quando compatível
    # (se múltiplas amostras existirem, combina exatamente como o Voicebox faz)
    with torch.inference_mode():
        if len(profile['samples']) == 1:
            voice_prompt, was_cached = await backend.create_voice_prompt(
                audio_path=ref_audio,
                reference_text=ref_text,
                use_cache=True,
            )
        else:
            combined_audio, combined_text = await backend.combine_voice_prompts(
                [s['audio_path'] for s in profile['samples']],
                [s['reference_text'] for s in profile['samples']],
            )
            combined_wav = voicebox_dir / 'data' / 'cache' / f"combined_{profile['id']}_headless.wav"
            save_audio(combined_audio, str(combined_wav), 24000)
            voice_prompt, was_cached = await backend.create_voice_prompt(
                audio_path=str(combined_wav),
                reference_text=combined_text,
                use_cache=True,
            )

        t_gen_start = time.perf_counter()
        # Cap seguro de max_new_tokens (~12Hz = 12 tokens/s) para evitar loops infinitos de EOS
        orig_gen_vc = backend.model.generate_voice_clone

        def bounded_gen_vc(*g_args, **g_kwargs):
            chunk_txt = g_kwargs.get('text') or (g_args[0] if g_args else '')
            if 'max_new_tokens' not in g_kwargs:
                # ~0.09s por caractere em pt-BR -> ~1.1 token/char, com folga generosa de 2x
                est_tokens = max(180, min(600, int(len(str(chunk_txt)) * 1.8)))
                g_kwargs['max_new_tokens'] = est_tokens
            return orig_gen_vc(*g_args, **g_kwargs)

        backend.model.generate_voice_clone = bounded_gen_vc
        audio, sample_rate = await generate_chunked(
            backend,
            text.strip(),
            voice_prompt,
            language=language or profile['language'] or 'pt',
            seed=seed,
            trim_fn=trim_tts_output,
            runaway_detector=has_tts_runaway,
            max_chunk_chars=max_chunk_chars,
            crossfade_ms=crossfade_ms,
        )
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
        'prompt_cached': was_cached,
        'output_wav': str(output_wav.resolve()),
        'sample_rate': int(sample_rate),
        'duration_seconds': round(duration, 2),
        'load_seconds': round(load_sec, 2),
        'gen_seconds': round(gen_sec, 2),
        'total_seconds': round(time.perf_counter() - t0, 2),
    }


def _install_zero_sync_code_predictor(qwen_wrapper) -> None:
    """
    Substitui o .generate() interno do code_predictor (que sempre gera exatamente 15 tokens fixos
    mas disparava 15 sincronizações GPU->CPU por frame no Windows WDDM) por um loop KV-cache direto
    sem sincronizações, mantendo o sampling (temperature/top_k/top_p) matematicamente idêntico.
    """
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
    parser = argparse.ArgumentParser(description='Voicebox Headless Cloned-Voice Worker')
    parser.add_argument('--voicebox-dir', default=r'C:\Projetos\voice')
    parser.add_argument('--profile', default='Minha Voz')
    parser.add_argument('--text', default='')
    parser.add_argument('--text-file', default='')
    parser.add_argument('--output', required=True)
    parser.add_argument('--model-size', default='1.7B', choices=['0.6B', '1.7B'])
    parser.add_argument('--language', default='pt')
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--max-chunk-chars', type=int, default=450)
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
        )
    )
    print("VOICEBOX_RESULT_JSON:" + json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
