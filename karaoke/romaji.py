"""Japonês em letras latinas. O tempo vem do alinhamento em japonês; o texto, da versão pronta se houver."""
import re
import unicodedata
from difflib import SequenceMatcher
from functools import cache
from statistics import median

JAPANESE = re.compile(r"[぀-ヿ㐀-鿿々]")


def has_japanese(text: str) -> bool:
    return bool(JAPANESE.search(text or ""))


@cache
def _katsu():
    import cutlet  # carrega o dicionário; só quando há japonês

    katsu = cutlet.Cutlet()
    katsu.use_foreign_spelling = False  # ポケモン é "pokemon", como se canta
    return katsu


def romanize_line(line: dict) -> dict:
    if not has_japanese(line["text"]):
        return line
    # tempo de cada caractere que não é espaço
    times = []
    for word in line["words"]:
        chars = "".join(word["text"].split())
        step = (word["end"] - word["start"]) / (len(chars) or 1)
        times += [(word["start"] + i * step, word["start"] + (i + 1) * step, word["probability"])
                  for i in range(len(chars))]

    nodes = _katsu().tagger(line["text"])
    total = sum(len("".join(n.surface.split())) for n in nodes) or 1
    words, text, begin, done = [], "", 0, 0
    for node, token in zip(nodes, _katsu().romaji_tokens(nodes)):
        done += len("".join(node.surface.split()))
        text += token.surface.strip()
        if token.space or node is nodes[-1]:
            if text:
                if times:
                    first = min(begin * len(times) // total, len(times) - 1)
                    last = max((done * len(times) + total - 1) // total - 1, first)
                    words.append({"text": (" " if words else "") + text, "start": round(times[first][0], 3),
                                  "end": round(times[last][1], 3), "probability": times[first][2]})
                else:
                    words.append({"text": (" " if words else "") + text})
            text, begin = "", done
    joined = "".join(w["text"] for w in words)
    return line | {"text": joined, "words": words if times else []}


def _letters(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"[^a-z0-9]", "", plain)


def transfer(converted: list, ready: list) -> list | None:
    """Passa os tempos das linhas convertidas para o romaji pronto. None se não for a mesma letra."""
    source = []  # (início, fim) de cada letra
    stream = ""
    for line in converted:
        for word in line["words"] or [line]:
            letters = _letters(word["text"])
            step = (word["end"] - word["start"]) / (len(letters) or 1)
            source += [(word["start"] + i * step, word["start"] + (i + 1) * step) for i in range(len(letters))]
            stream += letters

    spans, target = [], ""  # (linha, palavra, de, até)
    for n, line in enumerate(ready):
        for word in line["text"].split():
            letters = _letters(word)
            spans.append((n, word, len(target), len(target) + len(letters)))
            target += letters

    found = {}
    for a, b, size in SequenceMatcher(None, stream, target, autojunk=False).get_matching_blocks():
        for i in range(size):
            found[b + i] = source[a + i]
    if len(found) < 0.6 * len(target) or not target:
        return None

    words = [[] for _ in ready]
    for n, word, start, end in spans:
        times = [found[i] for i in range(start, end) if i in found]
        words[n].append((word, times))
    # linha sem nenhuma letra achada: usa o tempo dela, corrigido pela diferença das outras
    shifts = [times[0][0] - ready[n]["start"] for n, line in enumerate(words) for _, times in line[:1] if times]
    shift = median(shifts) if shifts else 0.0

    lines, previous = [], 0.0
    for n, line in enumerate(words):
        if not line:
            continue
        timed = []
        for word, times in line:
            start = max(times[0][0] if times else previous, previous)
            end = max(times[-1][1] if times else start, start)
            timed.append({"text": (" " if timed else "") + word, "start": round(start, 3), "end": round(end, 3),
                          "probability": 1.0 if times else 0.0})
            previous = start
        if not any(times for _, times in line):
            timed = []
            start, end = ready[n]["start"] + shift, ready[n]["end"] + shift
        else:
            start, end = timed[0]["start"], timed[-1]["end"]
        lines.append({"text": " ".join(w for w, _ in line), "start": round(start, 3), "end": round(end, 3),
                      "words": timed})
        previous = max(previous, start)
    # texto sem tempos próprios: a linha não ouvida ocupa o vão entre as vizinhas
    if not any(line["end"] for line in ready):
        for i, line in enumerate(lines):
            if not line["words"]:
                before = lines[i - 1]["end"] if i else 0.0
                after = next((l["start"] for l in lines[i + 1:] if l["words"]), before + 3.0)
                line["start"], line["end"] = before, max(after, before)
    return lines


def apply(timing: dict, ready: list | None) -> dict:
    converted = [romanize_line(line) for line in timing["lines"]]
    moved = ready and timing["source"] == "palavra" and transfer(converted, ready)
    return timing | {"lines": moved or converted}
