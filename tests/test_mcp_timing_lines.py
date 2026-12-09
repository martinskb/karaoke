import json
import os

import pytest

from mcp_letras.store import Store, StoreError

ID = "VoHQmp9l7cM"


def line(text, start, end):
    toks = text.split()
    step = (end - start) / len(toks)
    return {"text": text, "start": start, "end": end, "words": [
        {"text": ("" if i == 0 else " ") + t, "start": round(start + i * step, 3), "end": round(start + (i + 1) * step, 3),
         "probability": 0.5 + i / 100} for i, t in enumerate(toks)]}


TIMING = {"source": "palavra", "offset": 0.0, "lines": [
    line("Abertura", 1.0, 4.0), line("E a jornada continua", 16.0, 19.72), line("Vem, vem, vem", 23.5, 27.0),
    line("lixo 日本語", 30.0, 32.0), line("lixo 日本語", 33.0, 34.0)]}


@pytest.fixture
def root(tmp_path):
    songs = tmp_path / "songs"
    (songs / ID).mkdir(parents=True)
    (songs / ID / "meta.json").write_text("{}")
    (songs / ID / "timing.json").write_text(json.dumps(TIMING, ensure_ascii=False))
    return songs


def current(root):
    return json.loads((root / ID / "timing.json").read_text())


def test_add_between_lines_by_time(root):
    before = (root / ID / "timing.json").read_bytes()
    r = Store(root).add_timing_line(ID, "Siga em frente, vença tudo que vier.", 19.9, 23.3)
    assert r["inserted_at"] == 2 and r["overlaps"] == [] and r["timing_changed"] is True
    assert (root / ID / r["backup"]).read_bytes() == before
    got = current(root)["lines"]
    assert [l["text"] for l in got][1:4] == ["E a jornada continua", "Siga em frente, vença tudo que vier.", "Vem, vem, vem"]
    new = got[2]
    assert (new["start"], new["end"]) == (19.9, 23.3)
    assert new["words"][0]["start"] == 19.9 and new["words"][-1]["end"] == 23.3
    assert [w["text"] for w in new["words"]] == ["Siga", " em", " frente,", " vença", " tudo", " que", " vier."]
    starts = [w["start"] for w in new["words"]]
    assert starts == sorted(starts)
    assert got[:2] + got[3:] == TIMING["lines"]  # as outras linhas iguais


def test_add_after_index_and_overlap_warning(root):
    r = Store(root).add_timing_line(ID, "nova", 15.0, 18.0, after_index=0)
    assert r["inserted_at"] == 1 and r["overlaps"] and r["overlaps"][0]["text"] == "E a jornada continua"
    assert current(root)["lines"][1]["text"] == "nova"  # inseriu mesmo assim


@pytest.mark.parametrize("args", [
    dict(text="x", start=5, end=5), dict(text="x", start=6, end=5), dict(text="  ", start=1, end=2),
    dict(text="x", start=-1, end=2), dict(text="x", start="a", end=2), dict(text="x", start=True, end=2),
    dict(text="x", start=1, end=2, after_index=99), dict(text="x", start=1, end=float("nan"))])
def test_add_rejects_bad_input(root, args):
    before = (root / ID / "timing.json").read_bytes()
    with pytest.raises(StoreError):
        Store(root).add_timing_line(ID, **args)
    assert (root / ID / "timing.json").read_bytes() == before


def test_delete_by_index_and_text(root):
    before = (root / ID / "timing.json").read_bytes()
    r = Store(root).delete_timing_line(ID, line_index=4)
    assert r["found"] and r["deleted"]["text"] == "lixo 日本語" and r["lines_after"] == 4
    assert (root / ID / r["backup"]).read_bytes() == before
    assert current(root)["lines"] == TIMING["lines"][:4]
    r = Store(root).delete_timing_line(ID, old_text="Abertura")
    assert r["found"] and current(root)["lines"] == TIMING["lines"][1:4]


def test_delete_not_found_changes_nothing(root):
    before = sorted(os.listdir(root / ID))
    for kw in (dict(line_index=99), dict(old_text="não existe"), dict(line_index=0, old_text="outro")):
        r = Store(root).delete_timing_line(ID, **kw)
        assert r["found"] is False and r["timing_changed"] is False
    assert sorted(os.listdir(root / ID)) == before


def test_delete_ambiguous_text_refused(root):
    with pytest.raises(StoreError):
        Store(root).delete_timing_line(ID, old_text="lixo 日本語")
    assert current(root)["lines"] == TIMING["lines"]


def test_delete_needs_an_argument_and_keeps_last_line(root):
    with pytest.raises(StoreError):
        Store(root).delete_timing_line(ID)
    one = {**TIMING, "lines": TIMING["lines"][:1]}
    (root / ID / "timing.json").write_text(json.dumps(one))
    with pytest.raises(StoreError):
        Store(root).delete_timing_line(ID, line_index=0)


def test_dry_run(root):
    s = Store(root)
    assert s.add_timing_line(ID, "x", 1.0, 2.0, dry_run=True)["timing_changed"] is False
    assert s.delete_timing_line(ID, line_index=0, dry_run=True)["timing_changed"] is False
    assert current(root) == TIMING and not [p for p in os.listdir(root / ID) if p.endswith(".bak")]


@pytest.mark.parametrize("bad", ["../x", "..", "/etc", "a" * 12, ""])
def test_bad_ids(root, bad):
    s = Store(root)
    for call in (lambda: s.add_timing_line(bad, "x", 1, 2), lambda: s.delete_timing_line(bad, line_index=0)):
        with pytest.raises(StoreError):
            call()


def test_symlink_timing_blocked(root, tmp_path):
    outside = tmp_path / "fora.json"
    outside.write_text(json.dumps(TIMING))
    (root / ID / "timing.json").unlink()
    os.symlink(outside, root / ID / "timing.json")
    with pytest.raises(StoreError):
        Store(root).add_timing_line(ID, "x", 1, 2)
    with pytest.raises(StoreError):
        Store(root).delete_timing_line(ID, line_index=0)
    assert json.loads(outside.read_text()) == TIMING


def test_tools_over_http(root):
    from starlette.testclient import TestClient

    from mcp_letras.server import build_app
    token = "t" * 40
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    def call(client, name, args):
        r = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": name, "arguments": args}})
        return r.json()["result"]

    with TestClient(build_app(Store(root), token, ["testserver"])) as client:
        r = call(client, "add_timing_line", {"song_id": ID, "text": "Siga em frente", "start": 19.9, "end": 23.3})
        assert r["isError"] is False and current(root)["lines"][2]["text"] == "Siga em frente"
        r = call(client, "add_timing_line", {"song_id": ID, "text": "x", "start": 5, "end": 4})
        assert r["isError"] is True
        r = call(client, "delete_timing_line", {"song_id": ID, "line_index": 2})
        assert r["isError"] is False and current(root)["lines"] == TIMING["lines"]
        r = call(client, "delete_timing_line", {"song_id": ID, "line_index": 99})
        assert r["isError"] is False and '"found": false' in json.dumps(r).replace('\\"', '"')
