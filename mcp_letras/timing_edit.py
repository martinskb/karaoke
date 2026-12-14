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


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) == float("inf"):
        raise EditError(f"{name} precisa ser um número em segundos")
    return float(value)


def add_line(timing: dict, text: str, start, end, after_index=None) -> tuple[dict, dict]:
    """Insere uma linha nova. Não mexe em nenhuma linha existente."""
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise EditError("o texto da linha precisa ter de 1 a 500 caracteres")
    text = " ".join(text.split())
    start, end = round(_number(start, "start"), 3), round(_number(end, "end"), 3)
    if start < 0:
        raise EditError("start não pode ser negativo")
    if start >= end:
        raise EditError(f"start ({start}) precisa ser menor que end ({end})")
    lines = timing["lines"]
    if after_index is None:
        at = next((i for i, line in enumerate(lines) if line["start"] > start), len(lines))
    else:
        if isinstance(after_index, bool) or not isinstance(after_index, int) or not -1 <= after_index < len(lines):
            raise EditError(f"after_index precisa estar entre -1 e {len(lines) - 1}")
        at = after_index + 1
    gap = " " if any(w["text"].startswith(" ") for line in lines for w in line["words"]) else ""
    tokens, total, done, words = text.split(), sum(len(t) for t in text.split()), 0, []
    for k, token in enumerate(tokens):
        s = start if k == 0 else round(start + (end - start) * done / total, 3)
        done += len(token)
        e = end if k == len(tokens) - 1 else round(start + (end - start) * done / total, 3)
        words.append({"text": (gap if k else "") + token, "start": s, "end": e, "probability": 1.0})
    line = {"text": text, "start": start, "end": end, "words": words}
    new = copy.deepcopy(timing)
    new["lines"].insert(at, line)
    if new["lines"][:at] + new["lines"][at + 1:] != timing["lines"]:
        raise EditError("verificação falhou: outra linha mudou")
    overlaps = []
    for i, other in enumerate(timing["lines"]):
        shared = min(end, other["end"]) - max(start, other["start"])
        if shared > 0.25:
            overlaps.append({"index_before_insert": i, "text": other["text"], "overlap_seconds": round(shared, 3)})
    report = {"inserted_at": at, "line": line, "overlaps": overlaps,
              "out_of_order": (at > 0 and lines[at - 1]["start"] > start) or (at < len(lines) and lines[at]["start"] < start)}
    return new, report


def delete_line(timing: dict, line_index=None, old_text=None) -> tuple[dict, dict]:
    """Remove uma linha. Devolve (timing novo, relatório); sem mudança se não achar."""
    lines = timing["lines"]
    if line_index is None and old_text is None:
        raise EditError("informe line_index ou old_text")
    if line_index is not None and (isinstance(line_index, bool) or not isinstance(line_index, int)):
        raise EditError("line_index precisa ser um número inteiro")
    if old_text is not None and (not isinstance(old_text, str) or not old_text.strip()):
        raise EditError("old_text precisa ter texto")
    if line_index is not None:
        found = [line_index] if 0 <= line_index < len(lines) else []
        if found and old_text is not None and lines[line_index]["text"] != old_text:
            return timing, {"found": False, "reason": f"a linha {line_index} não tem exatamente esse texto"}
    else:
        found = [i for i, line in enumerate(lines) if line["text"] == old_text]
        if len(found) > 1:
            raise EditError(f"o texto aparece em {len(found)} linhas {found}; use line_index")
    if not found:
        return timing, {"found": False, "reason": "linha não encontrada"}
    if len(lines) == 1:
        raise EditError("não apago a última linha da música")
    index = found[0]
    new = copy.deepcopy(timing)
    gone = new["lines"].pop(index)
    if new["lines"] != lines[:index] + lines[index + 1:]:
        raise EditError("verificação falhou: outra linha mudou")
    return new, {"found": True, "deleted": {"index": index, "text": gone["text"], "start": gone["start"],
                                              "end": gone["end"], "words": len(gone["words"])},
                 "lines_before": len(lines), "lines_after": len(new["lines"])}


# Cantores do app (web/singers.js): 0 = "cor 1", 1 = "cor 2", 2 = "cor 3". A API aceita 0 a 5, mas só 0..2 têm cor.
SINGER_COUNT = 3


def parse_singer(value) -> list | None:
    """Valor do app para o campo `singers`: lista ordenada e sem repetição; None = limpar."""
    if value is None or value == []:
        return None
    items = value if isinstance(value, list) else [value]
    if not items or len(items) > SINGER_COUNT:
        raise EditError(f"singer precisa ter de 1 a {SINGER_COUNT} cantores")
    for item in items:
        if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item < SINGER_COUNT:
            raise EditError(f"singer {item!r} inválido: use 0, 1 ou 2 (ou null para limpar)")
    return sorted(set(items))


def set_singers(timing: dict, assignments: list) -> tuple[dict, dict]:
    """Muda só o campo `singers` das linhas pedidas. Itens inválidos são recusados; os válidos valem."""
    lines = timing["lines"]
    new = copy.deepcopy(timing)
    report = {"applied": [], "rejected": [], "unchanged_lines": [], "changed_lines": []}
    for number, item in enumerate(assignments):
        try:
            if not isinstance(item, dict) or "singer" not in item:
                raise EditError("cada item precisa de 'singer' (use null para limpar)")
            single, start, stop = item.get("line_index"), item.get("from_index"), item.get("to_index")
            if single is not None and (start is not None or stop is not None):
                raise EditError("use line_index OU from_index e to_index, não os dois")
            if single is not None:
                start = stop = single
            if start is None or stop is None:
                raise EditError("informe line_index, ou from_index e to_index")
            for value in (start, stop):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise EditError("os índices precisam ser números inteiros")
            if not 0 <= start <= stop < len(lines):
                raise EditError(f"índices fora do intervalo 0..{len(lines) - 1} (ou from_index > to_index)")
            singers = parse_singer(item["singer"])
        except EditError as error:
            report["rejected"].append({"item": number, "request": item if isinstance(item, dict) else str(item), "reason": str(error)})
            continue
        for index in range(start, stop + 1):
            line, before = new["lines"][index], new["lines"][index].get("singers")
            if singers is None:
                line.pop("singers", None)
            else:
                line["singers"] = list(singers)
            if (before or None) == singers:
                if index not in report["unchanged_lines"]:
                    report["unchanged_lines"].append(index)
            else:
                report["changed_lines"] = [c for c in report["changed_lines"] if c["index"] != index]
                report["changed_lines"].append({"index": index, "text": line["text"], "singers_before": before,
                                                "singers_after": singers})
        report["applied"].append({"item": number, "lines": [start, stop], "singers": singers})
    for before, after in zip(lines, new["lines"]):
        if {k: v for k, v in before.items() if k != "singers"} != {k: v for k, v in after.items() if k != "singers"}:
            raise EditError("verificação falhou: algo além de 'singers' mudou")
    report["changed_lines"].sort(key=lambda c: c["index"])
    return new, report
