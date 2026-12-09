"""Troca de texto dentro do timing.json sem mexer em tempo.

Só `text` (da linha e das palavras) pode mudar. `start`, `end` e `probability` das linhas e
palavras existentes ficam como estão. Se uma troca muda a quantidade de palavras, o tempo total
do trecho trocado é mantido e dividido pelo tamanho de cada palavra nova.
"""
import copy


class EditError(Exception):
    pass


def _spans(line: dict):
    """Posição (início, fim) de cada palavra dentro do texto da linha, ou None se não bater."""
    text, pos, spans = line["text"], 0, []
    for word in line["words"]:
        token = word["text"].strip()
        if not token:
            return None
        at = text.find(token, pos)
        if at < 0:
            return None
        spans.append((at, at + len(token)))
        pos = at + len(token)
    return spans


def _lead(word_text: str) -> str:
    return word_text[:len(word_text) - len(word_text.lstrip())]


def _replace_once(line: dict, a: int, b: int, new: str) -> dict:
    """Troca line.text[a:b] por `new`. Devolve {"retimed": bool}."""
    old_text = line["text"]
    words = line["words"]
    result = {"retimed": False}
    if not words:
        line["text"] = old_text[:a] + new + old_text[b:]
        return result
    spans = _spans(line)
    if spans is None:
        raise EditError("as palavras da linha não batem com o texto dela")
    hit = [i for i, (s, e) in enumerate(spans) if s < b and e > a]
    line["text"] = old_text[:a] + new + old_text[b:]
    if not hit:
        return result
    i, j = hit[0], hit[-1]
    from_ = min(spans[i][0], a)
    to = max(spans[j][1], b)
    glued = old_text[from_:a] + new + old_text[b:to]
    tokens = glued.split()
    if not tokens:
        raise EditError("a troca apagaria palavras; use um texto novo não vazio")
    old_words = words[i:j + 1]
    gap = " " if any(w["text"].startswith(" ") for w in words) else ""
    start, end = old_words[0]["start"], old_words[-1]["end"]
    if len(tokens) == len(old_words):
        made = [{**w, "text": (_lead(w["text"]) or (gap if k else "")) + t}
                for k, (w, t) in enumerate(zip(old_words, tokens))]
    else:
        result["retimed"] = True
        total = sum(len(t) for t in tokens)
        probability = sum(w["probability"] for w in old_words) / len(old_words)
        made, done = [], 0
        for k, token in enumerate(tokens):
            s = start if k == 0 else round(start + (end - start) * done / total, 3)
            done += len(token)
            e = end if k == len(tokens) - 1 else round(start + (end - start) * done / total, 3)
            made.append({"text": (_lead(old_words[0]["text"]) if k == 0 else gap) + token,
                         "start": s, "end": e, "probability": probability})
    line["words"] = words[:i] + made + words[j + 1:]
    return result


def apply(timing: dict, replacements: list) -> tuple[dict, dict]:
    """Devolve (timing novo, relatório). Não altera o original."""
    new = copy.deepcopy(timing)
    report = {"changed": [], "not_found": [], "lines_with_new_word_count": []}
    for swap in replacements:
        old, text = swap.get("old"), swap.get("new")
        if not isinstance(old, str) or not old.strip() or not isinstance(text, str) or not text.strip():
            raise EditError("cada troca precisa de 'old' e 'new' com texto")
        lines, count = [], 0
        for index, line in enumerate(new["lines"]):
            start = 0
            while (at := line["text"].find(old, start)) >= 0:
                try:
                    out = _replace_once(line, at, at + len(old), text)
                except EditError as error:
                    raise EditError(f"linha {index}: {error}")
                if out["retimed"] and index not in report["lines_with_new_word_count"]:
                    report["lines_with_new_word_count"].append(index)
                if index not in lines:
                    lines.append(index)
                count += 1
                start = at + len(text)
        if count:
            report["changed"].append({"old": old, "new": text, "occurrences": count, "lines": lines})
        else:
            report["not_found"].append(old)
    check(timing, new)
    return new, report


def check(before: dict, after: dict):
    """Garante que nenhum tempo mudou. Se mudou, a gravação é cancelada."""
    if len(before["lines"]) != len(after["lines"]) or {k: v for k, v in before.items() if k != "lines"} != \
            {k: v for k, v in after.items() if k != "lines"}:
        raise EditError("verificação falhou: estrutura mudou")
    for a, b in zip(before["lines"], after["lines"]):
        if (a["start"], a["end"]) != (b["start"], b["end"]) or {k: v for k, v in a.items() if k not in ("text", "words")} \
                != {k: v for k, v in b.items() if k not in ("text", "words")}:
            raise EditError("verificação falhou: tempo da linha mudou")
        if bool(a["words"]) != bool(b["words"]):
            raise EditError("verificação falhou: palavras mudaram de existência")
        if a["words"]:
            if (a["words"][0]["start"], a["words"][-1]["end"]) != (b["words"][0]["start"], b["words"][-1]["end"]):
                raise EditError("verificação falhou: tempo total das palavras mudou")
            ends = [w["start"] for w in b["words"]] + [b["words"][-1]["end"]]
            if any(x > y for x, y in zip(ends, ends[1:])):
                raise EditError("verificação falhou: palavras fora de ordem")
            if len(a["words"]) == len(b["words"]):
                for x, y in zip(a["words"], b["words"]):
                    if {k: v for k, v in x.items() if k != "text"} != {k: v for k, v in y.items() if k != "text"}:
                        raise EditError("verificação falhou: tempo de palavra mudou")
