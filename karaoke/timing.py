from statistics import mean, median

import unicodedata
from difflib import SequenceMatcher

import numpy as np

HOP = 0.1  # s


def shifted(lrc: list, shift: float) -> list:
    return [line | {"start": line["start"] + shift, "end": line["end"] + shift} for line in lrc]


def _fit(lrc: list, voiced: list):
    """Quanto as linhas caem onde há voz: (nota, deslocamento em s)."""
    if not voiced or not lrc:
        return 0.0, 0.0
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


def fit_to_voice(lines: list, voiced: list) -> list:
    """Linha só com a hora do LRC (sem palavras): o preenchimento acompanha o canto, não a pausa até a próxima linha."""
    result = []
    for i, line in enumerate(lines):
        words = line["text"].split()
        limit = lines[i + 1]["start"] if i + 1 < len(lines) else line["end"]
        low = line["start"] - 0.3
        spans = [(max(s, low), min(e, limit)) for s, e in voiced if min(e, limit) - max(s, low) >= 0.1]
        if line["words"] or not words or not spans:
            result.append(line)
            continue
        total, chars = sum(e - s for s, e in spans), sum(len(w) for w in words)
        def at(pos: float) -> float:  # tempo cantado -> hora, pulando as pausas
            for s, e in spans:
                if pos <= e - s + 1e-9:
                    return round(s + pos, 3)
                pos -= e - s
            return spans[-1][1]
        done, timed = 0, []
        for k, word in enumerate(words):
            begin = at(total * done / chars)
            done += len(word)
            timed.append({"text": (" " if k else "") + word, "start": begin, "end": at(total * done / chars), "probability": 1})
        result.append(line | {"start": timed[0]["start"], "end": timed[-1]["end"], "words": timed})
    return result


def choose(aligned, lrc, texts: list, voiced: list) -> dict:
    if merged := _merge(aligned, lrc, texts):
        source, lines = "palavra", merged
    elif lrc:
        source, lines = "linha", lrc
    else:
        return {"source": "espalhada", "offset": 0.0, "lines": spread(texts, voiced)}
    return {"source": source, "offset": 0.0, "lines": fit_to_voice(lines, voiced)}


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

