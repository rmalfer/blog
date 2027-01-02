"""
Normalizador Fonético e Segmentador Prosódico para Português Brasileiro (PT-BR) em TTS Neural.

Resolve os 3 problemas clássicos de modelos multilíngues (Qwen3-TTS / XTTS / ElevenLabs) em PT-BR:
1. Vogais médias abertas (/ɛ/, /ɔ/) sem acento gráfico na ortografia oficial que o modelo fecha
   por hipercorreção estatística ou influência de PT-PT (ex.: 'manchete' lido como 'manchête',
   'projeto' como 'projêto', 'nova/novos' como 'nôva/nôvos' por metafonia).
2. Anglicismos e siglas de IA/Engenharia que precisam de grafia fonética brasileira natural
   (ex.: 'dataset' -> 'deitasséti', 'deploy' -> 'deplói', 'LiDAR' -> 'Láidar').
3. Falta de fôlego / frases emendadas: preserva quebras de parágrafo, normaliza pontuação de
   respiração e divide o roteiro em unidades prosódicas curtas (1 a 2 frases) com tempos explícitos
   de silêncio de respiração em milissegundos.

IMPORTANTE: Este módulo altera SOMENTE a string invisível enviada ao sintetizador de voz.
Títulos, resumos e Show Notes exibidos no site e nos feeds continuam 100% na ortografia oficial.
"""

import re
from typing import Dict, List, Tuple

# 1. Siglas técnicas e domínios (case-sensitive ou fronteira de palavra)
ACRONYM_AND_TECH_RULES: List[Tuple[str, str]] = [
    (r'\bumfuturoproximo\.com\.br\b', 'um futuro próximo ponto com ponto b r'),
    (r'\bhttps?://\S+', ''),
    (r'\bLLMs\b', 'éle éle êmes'),
    (r'\bLLM\b', 'éle éle ême'),
    (r'\bVLAs\b', 'vê éle ás'),
    (r'\bVLA\b', 'vê éle á'),
    (r'\bGPUs\b', 'gê pê ús'),
    (r'\bGPU\b', 'gê pê ú'),
    (r'\bCPUs\b', 'cê pê ús'),
    (r'\bCPU\b', 'cê pê ú'),
    (r'\bNPUs\b', 'êne pê ús'),
    (r'\bNPU\b', 'êne pê ú'),
    (r'\bTPUs\b', 'tê pê ús'),
    (r'\bTPU\b', 'tê pê ú'),
    (r'\bDPUs\b', 'dê pê ús'),
    (r'\bDPU\b', 'dê pê ú'),
    (r'\bAPIs\b', 'á pê ís'),
    (r'\bAPI\b', 'á pê í'),
    (r'\bMCP\b', 'ême cê pê'),
    (r'\bSDKs\b', 'ésse dê cás'),
    (r'\bSDK\b', 'ésse dê cá'),
    (r'\bLGPD\b', 'éle gê pê dê'),
    (r'\bNR-12\b', 'êne érre doze'),
    (r'\bISO\s*10218\b', 'ísso dez mil duzentos e dezoito'),
    (r'\bRGB-D\b', 'érre gê bê dê'),
    (r'\bIMUs\b', 'í ême ús'),
    (r'\bIMU\b', 'í ême ú'),
    (r'\bLiDAR\b', 'Láidar'),
    (r'\bRAG\b', 'rágui'),
    (r'\bpgvector\b', 'pê gê véctor'),
    (r'\bPostgreSQL\b', 'Póstgres'),
    (r'\bQ4_K_M\b', 'quê quatro cá ême'),
    (r'\bFP16\b', 'éfe pê dezesseis'),
    (r'\bBF16\b', 'bê éfe dezesseis'),
    (r'\bGGUF\b', 'gê gê ú éfe'),
    (r'\bVRAM\b', 'vê rã'),
    (r'\bROI\b', 'érre ó í'),
    (r'\bCTOs\b', 'cê tê ós'),
    (r'\bCTO\b', 'cê tê ó'),
    (r'\bCEOs\b', 'cê ê ós'),
    (r'\bCEO\b', 'cê ê ó'),
    (r'\bIA\b', 'I Á'),
    (r'\bIAs\b', 'I Ás'),
    (r'\bvs\.\s*', 'vérsus '),
]

# 2. Anglicismos frequentes em artigos de IA/Engenharia -> pronúncia natural de locutor brasileiro
TECH_LOANWORDS_PTBR: Dict[str, str] = {
    'ollama': 'Olhama',
    'openai': 'Ôpen Êi Ái',
    'chatgpt': 'Cháti Gê Pê Tê',
    'deepseek': 'Dípi Sík',
    'claude': 'Clódi',
    'anthropic': 'Antrópic',
    'nvidia': 'Enídia',
    'apple': 'Épou',
    'podcasts': 'pódcasts',
    'podcast': 'pódcast',
    'spotify': 'Espótifái',
    'youtube': 'Iutúbi',
    'shorts': 'shórts',
    'reels': 'ríus',
    'tiktok': 'Tíqui Tóqui',
    'linkedin': 'Linquedín',
    'windows': 'Uíndous',
    'linux': 'Línucs',
    'open-source': 'ôpen sórce',
    'opensource': 'ôpen sórce',
    'dataset': 'deitasséti',
    'datasets': 'deitassétis',
    'chipset': 'chipséti',
    'chipsets': 'chipsétis',
    'headset': 'rédiséti',
    'benchmark': 'bêntimark',
    'benchmarks': 'bêntimarks',
    'framework': 'freimeuôrk',
    'frameworks': 'freimeuôrks',
    'deploy': 'deplói',
    'workflow': 'uôrkflôu',
    'workflows': 'uôrkflôus',
    'pipeline': 'páipeline',
    'pipelines': 'páipelines',
    'streaming': 'estríming',
    'fallback': 'fólbék',
    'fallbacks': 'fólbéks',
    'rate': 'rêit',
    'prompt': 'prômpt',
    'prompts': 'prômpts',
    'caching': 'quéshing',
    'cache': 'quésh',
    'fine-tuning': 'fáini túning',
    'hardware': 'rárdware',
    'software': 'sóftware',
    'cloud': 'cláud',
    'edge': 'édji',
    'deep': 'dípi',
    'tech': 'téqui',
    'hype': 'ráipi',
    'trade-offs': 'trêidi ófis',
    'trade-off': 'trêidi ófi',
    'evals': 'éváus',
    'startups': 'estartâpis',
    'startup': 'estartâpi',
    'spacex': 'ispêice équis',
    'starship': 'istárxip',
    'starlink': 'istárlinque',
    'blue origin': 'blú óridjin',
    'crispr': 'crísper',
    'tokens': 'tôquens',
    'token': 'tôquen',
    'online': 'onláini',
    'offline': 'ofiláini',
    'internet': 'internéti',
}

# 3. Léxico de Vogais Abertas e Metafonia do Português Brasileiro (PT-BR)
# Corrige paroxítonas sem acento gráfico em que redes neurais fecham o /ɛ/ -> /e/ ou /ɔ/ -> /o/
# (ex.: 'manchete' -> 'manchéte', 'projeto' -> 'projéto', 'nova/novos' -> 'nóva/nóvos').
PTBR_OPEN_VOWEL_LEXICON: Dict[str, str] = {
    # Palavras em -ete com /ɛ/ aberto no Brasil (evita 'manchête', 'sête')
    'manchete': 'manchéte',
    'manchetes': 'manchétes',
    'sete': 'séte',
    'caminhonete': 'caminhonéte',
    'marionete': 'marionéte',
    # Substantivos/adjetivos clássicos com /ɛ/ aberto em PT-BR (evita sotaque PT-PT 'projêto', 'procêsso')
    'projeto': 'projéto',
    'projetos': 'projétos',
    'objeto': 'objéto',
    'objetos': 'objétos',
    'processo': 'procésso',
    'processos': 'procéssos',
    'acesso': 'acésso',
    'acessos': 'acéssos',
    'sucesso': 'sucésso',
    'sucessos': 'sucéssos',
    'excesso': 'excésso',
    'excessos': 'excéssos',
    'progresso': 'progrésso',
    'congresso': 'congrésso',
    'aspecto': 'aspécto',
    'aspectos': 'aspéctos',
    'direto': 'diréto',
    'direta': 'diréta',
    'diretos': 'dirétos',
    'diretas': 'dirétas',
    'completo': 'compléto',
    'completa': 'compléta',
    'completos': 'complétos',
    'completas': 'complétas',
    'concreto': 'concréto',
    'concreta': 'concréta',
    'concretos': 'concrétos',
    'concretas': 'concrétas',
    'correto': 'corréto',
    'correta': 'corréta',
    'secreto': 'secréto',
    'secreta': 'secréta',
    'aberto': 'abérto',
    'aberta': 'abérta',
    'abertos': 'abértos',
    'abertas': 'abértas',
    'coberto': 'cobérto',
    'coberta': 'cobérta',
    'certo': 'cérto',
    'certa': 'cérta',
    'certos': 'cértos',
    'certas': 'cértas',
    'perto': 'pérto',
    'alerta': 'alérta',
    'alertas': 'alértas',
    'oferta': 'oférta',
    'ofertas': 'ofértas',
    'descoberta': 'descobérta',
    'descobertas': 'descobértas',
    'meta': 'méta',
    'metas': 'métas',
    'coleta': 'coléta',
    'seta': 'séta',
    'regra': 'régra',
    'regras': 'régras',
    'peça': 'péça',
    'peças': 'péças',
    'queda': 'quéda',
    'quedas': 'quédas',
    'tese': 'tése',
    'teses': 'téses',
    'esfera': 'esféra',
    'esferas': 'esféras',
    'zero': 'zéro',
    'elo': 'élo',
    'elos': 'élos',
    'pele': 'péle',
    'leve': 'léve',
    'leves': 'léves',
    'breve': 'bréve',
    'breves': 'bréves',
    'greve': 'gréve',
    'febre': 'fébre',
    'quebra': 'québra',
    'pedra': 'pédra',
    'guerra': 'guérra',
    'guerras': 'guérras',
    'terra': 'térra',
    'interno': 'intérno',
    'interna': 'intérna',
    'internos': 'intérnos',
    'internas': 'intérnas',
    'externo': 'extérno',
    'externa': 'extérna',
    'moderno': 'modérno',
    'moderna': 'modérna',
    'modernos': 'modérnos',
    'modernas': 'modérnas',
    'eterno': 'etérno',
    # Metafonia clássica do PT-BR (/ô/ no masc. singular -> /ó/ aberto no fem. e nos plurais!)
    'nova': 'nóva',
    'novas': 'nóvas',
    'novos': 'nóvos',
    'jogos': 'jógos',
    'fogos': 'fógos',
    'povos': 'póvos',
    'corpos': 'córpos',
    'postos': 'póstos',
    'impostos': 'impóstos',
    'opostos': 'opóstos',
    'oposta': 'opósta',
    'compostos': 'compóstos',
    'composta': 'compósta',
    'portos': 'pórtos',
    'mortos': 'mórtos',
    'morta': 'mórta',
    'esforços': 'esfórços',
    'reforços': 'refórços',
    'blocos': 'blócos',
    'bloco': 'blóco',
    'foco': 'fóco',
    'focos': 'fócos',
    'troca': 'tróca',
    'trocas': 'trócas',
    'prova': 'próva',
    'provas': 'próvas',
    'roda': 'róda',
    'rodas': 'ródas',
    'porta': 'pórta',
    'portas': 'pórtas',
    'forte': 'fórte',
    'fortes': 'fórtes',
    'sorte': 'sórte',
    'norte': 'nórte',
    'morte': 'mórte',
    'corte': 'córte',
    'cortes': 'córtes',
    'porte': 'pórte',
    'suporte': 'supórte',
    'transporte': 'transpórte',
    'esporte': 'espórte',
    'resposta': 'respósta',
    'respostas': 'respóstas',
    'proposta': 'propósta',
    'propostas': 'propóstas',
    'aposta': 'apósta',
    'apostas': 'apóstas',
    'amostra': 'amóstra',
    'amostras': 'amóstras',
    'rosto': 'rôsto',
    'olho': 'ôlho',
    'olhos': 'ólhos',
    'solo': 'sólo',
    'polo': 'pólo',
    'polos': 'pólos',
    'protocolo': 'protocólo',
    'protocolos': 'protocólos',
    'controle': 'contrôle',
    'controles': 'contrôles',
    'robô': 'robô',
    'robôs': 'robôs',
    'humanoide': 'umanóide',
    'humanoides': 'umanóides',
}


def _preserve_case(original: str, replacement: str) -> str:
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _apply_word_map(text: str, mapping: Dict[str, str]) -> str:
    if not mapping:
        return text
    # Ordena das chaves mais longas para as mais curtas para preservar termos compostos (ex.: open-source)
    keys_sorted = sorted(mapping.keys(), key=len, reverse=True)
    pattern = re.compile(
        r'(?<![\wÀ-ÿ-])(' + '|'.join(re.escape(k) for k in keys_sorted) + r')(?![\wÀ-ÿ-])',
        flags=re.IGNORECASE,
    )

    def _repl(match: re.Match) -> str:
        word = match.group(0)
        target = mapping.get(word.lower(), word)
        return _preserve_case(word, target)

    return pattern.sub(_repl, text)


def normalize_prosody_punctuation(text: str) -> str:
    """
    Garante pontuação de respiração natural para o Qwen3-TTS sem destruir parágrafos:
    - Preserva quebras de parágrafo duplas (`\\n\\n`) como marcadores de pausa longa.
    - Converte travessões soltos e dois-pontos colados em pausas respiráveis.
    - Insere vírgulas antes de conectivos adversativos/explicativos longos quando ausentes.
    """
    txt = (text or '').replace('\r\n', '\n').replace('\r', '\n')

    # Limpa markdown residual e rubricas entre colchetes
    txt = re.sub(r'```[\s\S]*?```', ' ', txt)
    txt = re.sub(r'[*#_`~>|]+', ' ', txt)
    txt = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', txt)
    txt = re.sub(r'\[[^\]]{1,45}\]', ' ', txt)
    txt = re.sub(r'\((?:pausa|vinheta|música|som|risos)[^)]*\)', ' ', txt, flags=re.IGNORECASE)

    # Normaliza travessões (em-dash / hífen cercado por espaços) para vírgula ou pausa clara
    txt = re.sub(r'\s+[—–-]\s+', ', ', txt)

    # Garante vírgula de respiração antes de conectivos clássicos quando precedidos por palavra sem pontuação
    txt = re.sub(
        r'(\w)\s+(mas|porém|contudo|entretanto|todavia|portanto|ou seja|além disso|por outro lado|na prática|nesse cenário)\b',
        r'\1, \2',
        txt,
        flags=re.IGNORECASE,
    )

    # Normaliza espaços horizontais preservando quebras de parágrafo (\n\n)
    paragraphs = []
    for raw_p in re.split(r'\n\s*\n+', txt):
        clean_p = re.sub(r'[ \t\n]+', ' ', raw_p).strip()
        if clean_p:
            if clean_p[-1] not in '.!?:;':
                clean_p += '.'
            paragraphs.append(clean_p)

    return '\n\n'.join(paragraphs)


def prepare_ptbr_tts_text(raw_text: str) -> str:
    """Pipeline completo: pontuação prosódica -> siglas -> anglicismos -> vogais abertas PT-BR."""
    txt = normalize_prosody_punctuation(raw_text)

    for pattern, repl in ACRONYM_AND_TECH_RULES:
        txt = re.sub(pattern, repl, txt)

    txt = _apply_word_map(txt, TECH_LOANWORDS_PTBR)
    txt = _apply_word_map(txt, PTBR_OPEN_VOWEL_LEXICON)

    # Limpeza final de espaços duplicados ou vírgulas repetidas
    txt = re.sub(r'\s+([,.;:!?])', r'\1', txt)
    txt = re.sub(r',{2,}', ',', txt)
    txt = re.sub(r'[ \t]{2,}', ' ', txt)
    return txt.strip()


def split_prosodic_segments_ptbr(
    prepared_text: str,
    max_chars: int = 210,
) -> List[Dict[str, object]]:
    """
    Divide um texto já preparado em segmentos curtos (1 a 2 sentenças, <= max_chars)
    com duração explícita de silêncio pós-segmento (`pause_ms`) para síntese sem correria:
      - Final de parágrafo: 620 ms
      - Interrogação / Exclamação (? / !): 380 ms
      - Ponto final (.): 310 ms
      - Dois-pontos / Ponto e vírgula (: / ;): 220 ms
      - Quebra longa em vírgula (,): 140 ms
    """
    segments: List[Dict[str, object]] = []
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n+', prepared_text or '') if p.strip()]

    # Quebra sentenças em . ! ? ; : seguidos de espaço ou fim de linha (preservando números decimais como 3.5)
    sent_split_re = re.compile(r'(?<=[.!?;:])\s+(?=[A-ZÀ-Ý0-9"“\'(])')

    for p_idx, para in enumerate(paragraphs):
        raw_sentences = [s.strip() for s in sent_split_re.split(para) if s.strip()]
        expanded: List[str] = []

        for sent in raw_sentences:
            if len(sent) <= max_chars:
                expanded.append(sent)
            else:
                # Divide sentença longa na vírgula mais próxima do meio para manter fôlego natural
                clauses = [c.strip() for c in re.split(r'(?<=,)\s+', sent) if c.strip()]
                buf = ''
                for cl in clauses:
                    cand = f'{buf} {cl}'.strip() if buf else cl
                    if len(cand) <= max_chars or not buf:
                        buf = cand
                    else:
                        expanded.append(buf)
                        buf = cl
                if buf:
                    expanded.append(buf)

        # Junta interjeições curtas (< 20 chars, ex.: 'Olá!') à frase seguinte do mesmo parágrafo para entonação natural
        merged_expanded: List[str] = []
        idx_e = 0
        while idx_e < len(expanded):
            cur_s = expanded[idx_e]
            if len(cur_s) < 20 and idx_e + 1 < len(expanded) and len(cur_s) + 1 + len(expanded[idx_e + 1]) <= max_chars:
                merged_expanded.append(f"{cur_s} {expanded[idx_e + 1]}")
                idx_e += 2
            else:
                merged_expanded.append(cur_s)
                idx_e += 1
        expanded = merged_expanded

        for s_idx, seg_txt in enumerate(expanded):
            is_para_end = (s_idx == len(expanded) - 1) and (p_idx < len(paragraphs) - 1)
            last_ch = seg_txt[-1] if seg_txt else '.'

            if is_para_end:
                pause_ms = 950
            elif last_ch in '?!':
                pause_ms = 680
            elif seg_txt.endswith('...'):
                pause_ms = 650
            elif last_ch in ':;':
                pause_ms = 480
            elif last_ch == ',':
                pause_ms = 320
            else:
                pause_ms = 600

            segments.append({
                'text': seg_txt,
                'pause_ms': pause_ms,
            })

    if segments:
        # Último segmento do áudio termina com tail suave
        segments[-1]['pause_ms'] = 300

    return segments
