from statistics import mean, median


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


def choose(aligned, lrc, texts: list, voiced: list) -> dict:
    if merged := _merge(aligned, lrc, texts):
        source, lines = "palavra", merged
    elif lrc:
        source, lines = "linha", lrc
    else:
        source, lines = "espalhada", spread(texts, voiced)
    return {"source": source, "offset": 0.0, "lines": lines}
