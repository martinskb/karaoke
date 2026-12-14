import json
import os
from typing import Annotated

import pytest
from pydantic import BaseModel, Field

from mcp_letras.store import Store, StoreError

ID = "o8FMqkaTDEQ"


# cópia do modelo do app (karaoke/app.py, branch main), para provar que o arquivo gravado continua válido
class Word(BaseModel):
    text: str
    start: float
    end: float
    probability: float


class Line(BaseModel):
    text: str = Field(max_length=300)
    start: float
    end: float
    words: list[Word] = Field(max_length=100)
    singers: list[Annotated[int, Field(ge=0, le=5)]] = Field(default=[], max_length=6)


class Timing(BaseModel):
    source: str
    offset: float
    lines: list[Line] = Field(max_length=1000)


def line(text, start, end, **extra):
    toks = text.split()
    step = (end - start) / len(toks)
    return {"text": text, "start": start, "end": end, "words": [
        {"text": ("" if i == 0 else " ") + t, "start": round(start + i * step, 3), "end": round(start + (i + 1) * step, 3),
         "probability": 0.8} for i, t in enumerate(toks)], **extra}


TIMING = {"source": "palavra", "offset": 0.0, "lines": [
    line("um dois", 1, 3), line("tres quatro", 4, 6, singers=[1]), line("cinco seis", 7, 9),
    line("sete oito", 10, 12, singers=[0, 2]), line("nove dez", 13, 15)]}


@pytest.fixture
def root(tmp_path):
    songs = tmp_path / "songs"
    (songs / ID).mkdir(parents=True)
    (songs / ID / "meta.json").write_text("{}")
    (songs / ID / "timing.json").write_text(json.dumps(TIMING))
    return songs


def current(root):
    return json.loads((root / ID / "timing.json").read_text())


def strip(timing):
    return [{k: v for k, v in l.items() if k != "singers"} for l in timing["lines"]]


def test_read_timing_shows_singers(root):
    got = Store(root).read_timing(ID)["lines"]
    assert [l["singers"] for l in got] == [None, [1], None, [0, 2], None]


def test_set_one_range_both_and_clear(root):
    before = (root / ID / "timing.json").read_bytes()
    r = Store(root).set_line_singer(ID, [
        {"line_index": 0, "singer": 0},
        {"from_index": 1, "to_index": 2, "singer": [1, 0]},   # os dois juntos, ordenado
        {"line_index": 3, "singer": None},                    # limpa
    ])
    assert r["rejected"] == [] and r["timing_changed"] is True
    assert (root / ID / r["backup"]).read_bytes() == before
    got = current(root)
    assert [l.get("singers") for l in got["lines"]] == [[0], [0, 1], [0, 1], None, None]
    assert "singers" not in got["lines"][3]            # limpar remove a chave, como o editor
    assert strip(got) == strip(TIMING)                 # texto, tempos e palavras iguais
    Timing.model_validate(got)                         # continua válido para o app


def test_invalid_items_rejected_valid_applied(root):
    r = Store(root).set_line_singer(ID, [
        {"line_index": 99, "singer": 0}, {"line_index": 0, "singer": 3}, {"line_index": 0, "singer": "azul"},
        {"line_index": 0}, {"from_index": 3, "to_index": 1, "singer": 0}, {"line_index": -1, "singer": 0},
        {"line_index": 0, "from_index": 0, "to_index": 1, "singer": 0}, {"line_index": 4, "singer": 2}])
    assert [x["item"] for x in r["rejected"]] == [0, 1, 2, 3, 4, 5, 6]
    assert [l.get("singers") for l in current(root)["lines"]] == [None, [1], None, [0, 2], [2]]


def test_nothing_valid_writes_nothing(root):
    before = sorted(os.listdir(root / ID))
    r = Store(root).set_line_singer(ID, [{"line_index": 99, "singer": 0}])
    assert r["timing_changed"] is False and r["backup"] is None and sorted(os.listdir(root / ID)) == before
    r = Store(root).set_line_singer(ID, [{"line_index": 1, "singer": 1}])  # já é assim
    assert r["timing_changed"] is False and r["unchanged_lines"] == [1]


def test_dry_run(root):
    r = Store(root).set_line_singer(ID, [{"line_index": 0, "singer": 2}], dry_run=True)
    assert r["changed_lines"][0]["singers_after"] == [2] and r["timing_changed"] is False
    assert current(root) == TIMING and not [p for p in os.listdir(root / ID) if p.endswith(".bak")]


def test_other_tools_keep_singers(root):
    s = Store(root)
    s.update_timing_text(ID, [{"old": "tres quatro", "new": "três quatro"}])
    s.add_timing_line(ID, "novo", 16, 17)
    s.delete_timing_line(ID, line_index=0)
    got = current(root)["lines"]
    assert got[0]["text"] == "três quatro" and got[0]["singers"] == [1]
    assert next(l for l in got if l["text"] == "sete oito")["singers"] == [0, 2]


@pytest.mark.parametrize("bad", [[], "x", None, [{"line_index": 0, "singer": 0}] * 201])
def test_bad_assignments(root, bad):
    with pytest.raises(StoreError):
        Store(root).set_line_singer(ID, bad)


@pytest.mark.parametrize("bad", ["../x", "..", "/etc", "a" * 12, ""])
def test_bad_ids(root, bad):
    with pytest.raises(StoreError):
        Store(root).set_line_singer(bad, [{"line_index": 0, "singer": 0}])


def test_symlink_blocked(root, tmp_path):
    outside = tmp_path / "fora.json"
    outside.write_text(json.dumps(TIMING))
    (root / ID / "timing.json").unlink()
    os.symlink(outside, root / ID / "timing.json")
    with pytest.raises(StoreError):
        Store(root).set_line_singer(ID, [{"line_index": 0, "singer": 0}])
    assert json.loads(outside.read_text()) == TIMING


def test_over_http(root):
    from starlette.testclient import TestClient

    from mcp_letras.server import build_app
    token = "t" * 40
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    with TestClient(build_app(Store(root), token, ["testserver"])) as client:
        r = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "set_line_singer", "arguments": {"song_id": ID, "dry_run": True,
                                                     "assignments": [{"line_index": 0, "singer": [0, 1]}, {"line_index": 50, "singer": 0}]}}})
        body = r.json()["result"]
        assert body["isError"] is False
        text = json.loads(body["content"][0]["text"])
        assert text["changed_lines"][0]["singers_after"] == [0, 1] and len(text["rejected"]) == 1
        tools = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
        doc = next(t for t in tools if t["name"] == "set_line_singer")["description"]
        assert "cor 1" in doc and "null" in doc
    assert current(root) == TIMING
