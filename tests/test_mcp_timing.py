import copy
import json
import os

import pytest

from mcp_letras.store import Store, StoreError

ID = "VoHQmp9l7cM"


def w(text, start, end, p=0.9):
    return {"text": text, "start": start, "end": end, "probability": p}


TIMING = {"source": "palavra", "offset": 0.0, "lines": [
    {"text": "Pokémon, os latos", "start": 10.0, "end": 12.0,
     "words": [w("Pokémon,", 10.0, 10.8, .91), w(" os", 10.8, 11.0, .8), w(" latos", 11.0, 12.0, .5)]},
    {"text": "dá um milho de voo", "start": 12.0, "end": 15.0,
     "words": [w("dá", 12.0, 12.5, .7), w(" um", 12.5, 13.0, .6), w(" milho", 13.0, 13.8, .5),
               w(" de", 13.8, 14.2, .4), w(" voo", 14.2, 15.0, .3)]},
    {"text": "não há motivo para nos render", "start": 15.0, "end": 18.0,
     "words": [w("não", 15.0, 15.3), w(" há", 15.3, 15.6), w(" motivo", 15.6, 16.2), w(" para", 16.2, 16.6),
               w(" nos", 16.6, 17.0), w(" render", 17.0, 18.0, .42)]},
    {"text": "Matane queime todo o seu poder", "start": 18.0, "end": 22.0,
     "words": [w("Matane", 18.0, 19.0, .2), w(" queime", 19.0, 19.8), w(" todo", 19.8, 20.4), w(" o", 20.4, 20.6),
               w(" seu", 20.6, 21.0), w(" poder", 21.0, 22.0)]},
    {"text": "linha sem palavras", "start": 22.0, "end": 24.0, "words": []},
]}

SWAPS = [
    {"old": "os latos", "new": "os laços"},
    {"old": "um milho de voo", "new": "um milhão de volts"},
    {"old": "não há motivo para nos render", "new": "não há motivo para nos rendermos"},
    {"old": "Matane queime todo o seu poder", "new": "E com Z! Batalhe e queime todo seu poder"},
    {"old": "Rico Studios", "new": "Raccoon Studios"},
]


@pytest.fixture
def root(tmp_path):
    songs = tmp_path / "songs"
    (songs / ID).mkdir(parents=True)
    (songs / ID / "meta.json").write_text(json.dumps({"title": "XYZ"}))
    (songs / ID / "timing.json").write_text(json.dumps(TIMING, ensure_ascii=False))
    return songs


def times(timing):
    return [(l["start"], l["end"], [(x["start"], x["end"]) for x in l["words"]]) for l in timing["lines"]]


def test_read_timing(root):
    got = Store(root).read_timing(ID)
    assert got["lines"][0]["words"][1]["text"] == " os" and got["lines"][1]["end"] == 15.0


def test_xyz_swaps(root):
    before = (root / ID / "timing.json").read_bytes()
    report = Store(root).update_timing_text(ID, SWAPS)
    assert report["not_found"] == ["Rico Studios"] and report["timing_changed"] is True
    assert (root / ID / report["backup"]).read_bytes() == before
    after = json.loads((root / ID / "timing.json").read_text())
    lines = after["lines"]
    assert lines[0]["text"] == "Pokémon, os laços" and lines[0]["words"][2]["text"] == " laços"
    assert lines[1]["text"] == "dá um milhão de volts"
    assert [x["text"] for x in lines[1]["words"]] == ["dá", " um", " milhão", " de", " volts"]
    assert lines[2]["text"] == "não há motivo para nos rendermos" and lines[2]["words"][-1]["text"] == " rendermos"
    assert lines[3]["text"] == "E com Z! Batalhe e queime todo seu poder"
    assert " ".join(x["text"].strip() for x in lines[3]["words"]) == lines[3]["text"]
    # mesmos tempos de linha, e mesmo tempo total em todas as linhas
    for old, new in zip(TIMING["lines"], lines):
        assert (old["start"], old["end"]) == (new["start"], new["end"])
        if old["words"]:
            assert (old["words"][0]["start"], old["words"][-1]["end"]) == (new["words"][0]["start"], new["words"][-1]["end"])
    # linhas 0, 1 e 2 mantêm cada palavra com o mesmo tempo e probabilidade
    for i in (0, 1, 2):
        assert times(after)[i] == times(TIMING)[i]
        assert [x["probability"] for x in lines[i]["words"]] == [x["probability"] for x in TIMING["lines"][i]["words"]]
    assert sorted(report["lines_with_new_word_count"]) == [3]
    # nada mais mudou: meta intacto, backup do timing existe, outros campos iguais
    assert after["source"] == "palavra" and after["lines"][4] == TIMING["lines"][4]


def test_word_count_change_keeps_total_time(root):
    Store(root).update_timing_text(ID, [{"old": "Matane", "new": "E com Z! Batalhe"}])
    line = json.loads((root / ID / "timing.json").read_text())["lines"][3]
    assert [x["text"] for x in line["words"]][:4] == ["E", " com", " Z!", " Batalhe"]
    assert line["words"][0]["start"] == 18.0 and line["words"][3]["end"] == 19.0
    starts = [x["start"] for x in line["words"]]
    assert starts == sorted(starts)


def test_not_found_writes_nothing(root):
    before = sorted(os.listdir(root / ID))
    report = Store(root).update_timing_text(ID, [{"old": "texto que não existe", "new": "x"}])
    assert report["not_found"] == ["texto que não existe"] and report["timing_changed"] is False
    assert sorted(os.listdir(root / ID)) == before


def test_dry_run_writes_nothing(root):
    before = (root / ID / "timing.json").read_bytes()
    report = Store(root).update_timing_text(ID, SWAPS[:1], dry_run=True)
    assert report["changed"] and report["timing_changed"] is False
    assert (root / ID / "timing.json").read_bytes() == before
    assert [p for p in os.listdir(root / ID) if p.endswith(".bak")] == []


@pytest.mark.parametrize("bad", [[], [{"old": "", "new": "x"}], [{"old": "os", "new": " "}], [{"old": "os"}], "x"])
def test_bad_requests(root, bad):
    before = (root / ID / "timing.json").read_bytes()
    with pytest.raises(StoreError):
        Store(root).update_timing_text(ID, bad)
    assert (root / ID / "timing.json").read_bytes() == before


@pytest.mark.parametrize("bad", ["../x", "..", "/etc", "a" * 12, "", "VoHQmp9l7cM/.."])
def test_bad_ids_blocked(root, bad):
    for call in (Store(root).read_timing, lambda i: Store(root).update_timing_text(i, SWAPS)):
        with pytest.raises(StoreError):
            call(bad)


def test_timing_symlink_blocked(root, tmp_path):
    outside = tmp_path / "fora.json"
    outside.write_text(json.dumps(TIMING))
    (root / ID / "timing.json").unlink()
    os.symlink(outside, root / ID / "timing.json")
    with pytest.raises(StoreError):
        Store(root).update_timing_text(ID, SWAPS)
    assert json.loads(outside.read_text()) == TIMING


def test_misaligned_words_refuse(root):
    broken = copy.deepcopy(TIMING)
    broken["lines"][0]["words"][2]["text"] = " outra"
    (root / ID / "timing.json").write_text(json.dumps(broken, ensure_ascii=False))
    before = (root / ID / "timing.json").read_bytes()
    with pytest.raises(StoreError):
        Store(root).update_timing_text(ID, [{"old": "os latos", "new": "os laços"}])
    assert (root / ID / "timing.json").read_bytes() == before


def test_two_saves_same_second_get_distinct_backups(root):
    a = Store(root).update_timing_text(ID, [{"old": "os latos", "new": "os laços"}])["backup"]
    b = Store(root).update_timing_text(ID, [{"old": "os laços", "new": "os lações"}])["backup"]
    assert a != b
