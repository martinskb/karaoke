from statistics import mean, median


def _aligned_ok(aligned, lrc, texts) -> bool:
    if not aligned or len(aligned) != len(texts):
        return False
    probs = [w["probability"] for line in aligned for w in line["words"]]
    if not probs or mean(probs) < 0.4:
        return False
    if lrc and len(lrc) == len(aligned):
        # um deslocamento constante (introdução do clipe) não conta como erro
        diffs = [a["start"] - b["start"] for a, b in zip(aligned, lrc)]
        shift = median(diffs)
        return mean(abs(d - shift) for d in diffs) <= 2.0
    return True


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
    if _aligned_ok(aligned, lrc, texts):
        source, lines = "palavra", aligned
    elif lrc:
        source, lines = "linha", lrc
    else:
        source, lines = "espalhada", spread(texts, voiced)
    return {"source": source, "offset": 0.0, "lines": lines}
