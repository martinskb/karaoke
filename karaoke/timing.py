from statistics import mean, median

import unicodedata
from difflib import SequenceMatcher

HOP = 0.1  # s


def shifted(lrc: list, shift: float) -> list:
    return [line | {"start": line["start"] + shift, "end": line["end"] + shift} for line in lrc]


def _fit(lrc: list, voiced: list):
    """Quanto as linhas caem onde há voz: (nota, deslocamento em s)."""
    if not voiced or not lrc:
        return 0.0, 0.0
    import numpy as np  # só quem alinha precisa: a ponte não tem numpy
    mask = -np.ones(int((voiced[-1][1] + 120) / HOP))
    for start, end in voiced:
        mask[int(start / HOP):int(end / HOP)] = 1
    spans = [(line["start"], min(line["end"], line["start"] + 5)) for line in lrc]
    size = sum(end - start for start, end in spans) / HOP or 1

    def score(shift):
        total = 0.0
        for start, end in spans:
            a, b = max(round((start + shift) / HOP), 0), max(round((end + shift) / HOP), 0)
            total += mask[a:b].sum() - 0.5 * mask[max(a - 10, 0):a].sum()  # antes da linha há um respiro
        return total / size

    # em empate, o menor deslocamento
    best = max(sorted((i * HOP for i in range(-300, 601)), key=abs), key=score)
    return float(score(best)), round(best, 1)


def best_fit(candidates: list, voiced: list):
    """(índice da letra que melhor encaixa na voz, deslocamento)."""
    fits = [_fit(lrc, voiced) for lrc in candidates]
    index = max(range(len(fits)), key=lambda i: fits[i][0])
    return index, fits[index][1]


def windows(lrc: list, voiced: list = ()) -> list:
    """Trecho de áudio em que cada linha é alinhada: em ordem, sem sobrepor."""
    result, floor = [], 0.0
    for i, line in enumerate(lrc):
        start = max(line["start"] - 0.2, floor)
        # a marca de fim do LRCLIB pode vir cedo: se a voz continua antes da próxima linha, vai junto
        limit = lrc[i + 1]["start"] if i + 1 < len(lrc) else line["end"]
        sung = max((min(e, limit) for s, e in voiced if s < limit and e > line["start"]), default=0)
        end = max(min(max(line["end"], sung), line["start"] + 12) - 0.2, start + 0.1)
        result.append({"start": round(start, 3), "end": round(end, 3), "text": line["text"]})
        floor = result[-1]["end"]
    return result


def sung(lines: list, voiced: list) -> list:
    """Só o que foi ouvido onde há voz: no instrumental o modelo às vezes inventa."""
    return [line for line in lines if any(line["start"] < e and line["end"] > s for s, e in voiced)]


def holes(lines: list, voiced: list, least: float = 1.5) -> list:
    """Trechos com voz que ficaram sem letra."""
    found = []
    for start, end in voiced:
        at = start
        for line in lines:
            if line["end"] <= at or line["start"] >= end:
                continue
            if line["start"] - at >= least:
                found.append((at, line["start"]))
            at = line["end"]
        if end - at >= least:
            found.append((at, end))
    return found


def squashed(words: list) -> int:
    """Palavras sem duração: o alinhador desistiu e empilhou tudo num instante."""
    return sum(w["end"] - w["start"] < 0.05 for w in words)


def _after_breath(word: dict, voiced: list) -> dict:
    for (_, quiet), (back, _) in zip(voiced, voiced[1:]):
        if word["start"] < back < word["end"] - 0.1 and back - quiet >= 0.5:
            return word | {"start": back}
    return word


def repair(lines: list, realign, voiced: list) -> list:
    """Refaz sozinha (realign(i) -> palavras) cada linha espremida, se sair melhor."""
    result = []
    for i, line in enumerate(lines):
        words = line["words"]
        if squashed(words) >= 2:
            again = realign(i)
            if again and squashed(again) < squashed(words):
                words = again
        words = [_after_breath(w, voiced) for w in words]
        if words != line["words"]:
            line = line | {"words": words, "start": words[0]["start"], "end": words[-1]["end"]}
        result.append(line)
    return result


def _merge(aligned, lrc, texts):
    """Linhas alinhadas utilizáveis, ou None se o alinhamento não presta."""
    if not aligned or len(aligned) != len(texts):
        return None
    probs = [w["probability"] for line in aligned for w in line["words"]]
    if not probs or mean(probs) < 0.4:
        return None
    if not lrc or len(lrc) != len(aligned):
        return aligned
    # um deslocamento constante (introdução do clipe) não conta como erro
    shift = median(a["start"] - b["start"] for a, b in zip(aligned, lrc))
    good = [abs(a["start"] - b["start"] - shift) <= 1.5 and a["end"] - a["start"] >= 0.3 for a, b in zip(aligned, lrc)]
    if sum(good) * 3 < len(good) * 2:
        return None
    # linha perdida (refrão repetido, solo) usa o tempo do LRCLIB
    return [a if ok else b | {"start": b["start"] + shift, "end": b["end"] + shift, "words": []}
            for a, b, ok in zip(aligned, lrc, good)]


def spread(texts: list, voiced: list) -> list:
    voiced = voiced or [(0.0, 4.0 * len(texts))]
    total = sum(e - s for s, e in voiced)
    chars = sum(len(t) for t in texts) or 1

    def at(pos: float, is_end: bool) -> float:
        for s, e in voiced:
            if pos < e - s - 1e-9 or (is_end and pos <= e - s + 1e-9):
                return round(s + pos, 3)
            pos -= e - s
        return voiced[-1][1]

    lines, done = [], 0
    for text in texts:
        start = at(total * done / chars, False)
        done += len(text)
        lines.append({"text": text, "start": start, "end": at(total * done / chars, True), "words": []})
    return lines


def _trim(word: dict, voiced: list) -> dict:
    """Palavra esticada por cima de um silêncio: fica só onde há voz."""
    start, end = word["start"], word["end"]
    if end - start < 0.3:
        return word
    spans = [(max(s, start), min(e, end)) for s, e in voiced if min(e, end) - max(s, start) >= 0.05]
    if not spans or sum(e - s for s, e in spans) >= 0.5 * (end - start):
        return word
    start, end = max(spans, key=lambda span: span[1] - span[0])  # onde ela é de fato cantada
    return word | {"start": start, "end": end}


def voiced_from_melody(midi: list, hop: float, gap: float = 0.25) -> list:
    """Onde a voz canta, pela melodia (quadros com nota); pausas menores que `gap` não separam."""
    spans = []
    for i, note in enumerate(midi):
        if note is None:
            continue
        t = i * hop
        if spans and t - spans[-1][1] <= gap:
            spans[-1][1] = t + hop
        else:
            spans.append([t, t + hop])
    return [(round(s, 3), round(e, 3)) for s, e in spans]


def tidy(lines: list, voiced: list, strict: bool = True, least: float = 0.0) -> list:
    """Põe os tempos das palavras no ritmo do canto: linha sem palavras ou espremida é refeita onde há voz,
    palavra esticada por cima de silêncio é encolhida e nada fica fora de ordem.
    strict=False (edição à mão): só refaz linha vazia ou espremida, sem encolher nem reordenar o que a pessoa pôs.
    least: fração mínima da linha com voz para refazer as palavras (a melodia falha em rap, por exemplo)."""
    result, floor = [], 0.0
    for i, line in enumerate(lines):
        words = line["words"]
        limit = lines[i + 1]["start"] if i + 1 < len(lines) else line["end"]
        low = max(line["start"] - 0.3, floor)
        spans = [(max(s, low), min(e, limit)) for s, e in voiced if min(e, limit) - max(s, low) >= 0.1]
        texts = line["text"].split()
        window = max(limit - low, 0.1)
        if (not words or squashed(words) >= 2) and texts and spans and sum(e - s for s, e in spans) >= least * min(window, 3.0):
            total, chars = sum(e - s for s, e in spans), sum(len(t) for t in texts)

            def at(pos: float) -> float:  # tempo cantado -> hora, pulando as pausas
                for s, e in spans:
                    if pos <= e - s + 1e-9:
                        return round(s + pos, 3)
                    pos -= e - s
                return spans[-1][1]
            done, words = 0, []
            for k, text in enumerate(texts):
                begin = at(total * done / chars)
                done += len(text)
                words.append({"text": (" " if k else "") + text, "start": begin, "end": at(total * done / chars), "probability": 1})
        elif words and strict:
            fixed, edge = [], floor
            for w in words:
                w = _trim(w, voiced)
                start = max(w["start"], edge)
                fixed.append(w | {"start": start, "end": max(w["end"], start + 0.05)})
                edge = fixed[-1]["end"]
            words = fixed
        if words and words != line["words"]:
            line = line | {"start": words[0]["start"], "end": words[-1]["end"], "words": words}
        result.append(line)
        floor = line["end"]
    return result


def heard_key(line: dict) -> str:
    """O que foi ouvido: se o texto ou o tempo da frase muda, ela precisa ser ouvida de novo."""
    return f"{line['start']:.2f}-{line['end']:.2f} {line['text']}"


def stamp(line: dict) -> dict:
    return line | {"ouvida": heard_key(line)}


def unheard(timing: dict | None) -> bool:
    return bool(timing) and any(line["text"].split() and line.get("ouvida") != heard_key(line) for line in timing["lines"])


def apply_heard(lines: list, found: dict) -> list:
    """Põe nas frases os tempos ouvidos na voz (gpu/listen.py). Se a frase não foi reconhecida, os de antes ficam."""
    result = []
    for line in lines:
        words, texts = found.get(heard_key(line)), line["text"].split()
        if words is None:  # não estava na leva, ou mudou enquanto era ouvida
            result.append(line)
            continue
        good = (len(words) == len(texts) and squashed(words) < 2 and all(a["end"] <= b["start"] + 0.02 for a, b in zip(words, words[1:]))
                and mean(w["probability"] for w in words) >= 0.2 and words[-1]["end"] - words[0]["start"] >= 0.5 * (line["end"] - line["start"]))
        if good:
            words = [{"text": (" " if k else "") + text} | {n: v for n, v in word.items() if v is not None}
                     for k, (text, word) in enumerate(zip(texts, words))]
            line = line | {"start": words[0]["start"], "end": words[-1]["end"], "words": words}
        result.append(stamp(line))  # reconhecida ou não, já foi ouvida: não volta para a fila
    for k, (line, after) in enumerate(zip(result, result[1:])):
        # a tela troca de frase quando a próxima começa: a cor da última palavra tem de terminar até lá
        if line["words"] and line["words"][-1]["start"] < after["start"] < line["end"]:
            last = line["words"][-1] | {"end": after["start"]}
            result[k] = line | {"end": after["start"], "words": [*line["words"][:-1], last]}
            if "ouvida" in line:
                result[k] = stamp(result[k])  # a marca guarda os tempos
    return result


def without_backing(lines: list) -> list:
    """Voz de fundo "(assim)" cantada junto da principal sai: ninguém canta as duas em sequência.
    Se a letra inteira é assim, fica como está."""
    def backing(line):
        text = line["text"].strip()
        return text.startswith("(") and text.endswith(")")
    kept = [line for line in lines if not backing(line)]
    return kept if len(kept) * 2 >= len(lines) else lines


def choose(aligned, lrc, texts: list, voiced: list) -> dict:
    if merged := _merge(aligned, lrc, texts):
        source, lines = "palavra", merged
    elif lrc:
        source, lines = "linha", lrc
    else:
        return {"source": "espalhada", "offset": 0.0, "lines": spread(texts, voiced)}
    return {"source": source, "offset": 0.0, "lines": tidy(without_backing(lines), voiced)}


def pick_language(probs: dict, chosen: str) -> str:
    """O botão de idioma nasce em português: se a voz claramente é outra, vale o que se ouve."""
    best = max(("pt", "en", "ja"), key=lambda k: probs.get(k, 0))
    return best if probs.get(best, 0) > 0.6 else chosen


def anchor_shift(heard: list, lrc: list, limit: float = 60.0) -> float | None:
    """Deslocamento da letra pelas palavras ouvidas no começo: mediana de (onde se ouve - onde a letra marca)."""
    diffs = []
    for line in lrc:
        if line["start"] > limit:
            break
        want = _plain(line["text"])
        if len(want) < 8:  # "Hey" casa com qualquer coisa
            continue
        best = None
        for part in heard:
            score = SequenceMatcher(None, want, _plain(part["text"])[:len(want)]).ratio()
            if score >= 0.75 and abs(part["start"] - line["start"]) < 30 and (best is None or score > best[0]):
                best = (score, part["start"] - line["start"])
        if best:
            diffs.append(best[1])
    return round(median(diffs), 2) if len(diffs) >= 2 else None


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if c.isalnum())


def speech_end(heard: list, text: str) -> int | None:
    """Índice da palavra ouvida em que a frase da letra começa; o que vem antes é fala."""
    first = text.split()[:3]
    wanted = _plain("".join(first))
    best, index = 0.7, None  # menos que isso é outra frase
    for k in range(len(heard)):
        got = _plain("".join(w["text"] for w in heard[k:k + len(first)]))
        if (score := SequenceMatcher(None, wanted, got).ratio()) > best:
            best, index = score, k
    return index


def with_speech(timing: dict, spoken: list) -> dict:
    """Encaixa a narração antes da frase que o banco de letras marcou em cima dela."""
    if timing["source"] != "palavra":
        return timing
    lines = list(timing["lines"])
    for found in reversed(spoken):
        lines[found["index"]:found["index"] + 1] = [*found["speech"], found["line"]]
    return timing | {"lines": lines}

