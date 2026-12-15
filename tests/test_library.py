import json
import pytest
from karaoke.library import Library

ID = "abcdefghijk"


def test_create_is_idempotent(tmp_path):
    lib = Library(tmp_path)
    lib.create({"id": ID, "title": "A"})
    assert lib.create({"id": ID, "title": "B"})["title"] == "A"
    assert len(lib.list()) == 1


@pytest.mark.parametrize("bad", ["..", "../etc/pass", "abc", "abcdefghij/"])
def test_rejects_bad_id(tmp_path, bad):
    with pytest.raises(ValueError):
        Library(tmp_path).dir(bad)


def test_update_timing_and_delete(tmp_path):
    lib = Library(tmp_path)
    lib.create({"id": ID, "state": "fila"})
    lib.update(ID, state="pronta")
    lib.write_timing(ID, {"offset": 1.0})
    assert lib.get(ID)["state"] == "pronta"
    assert lib.read_timing(ID) == {"offset": 1.0}
    lib.delete(ID)
    assert lib.get(ID) is None and lib.list() == []
def test_saving_timing_fills_lines_without_word_times_from_the_melody(tmp_path):
    lib = Library(tmp_path)
    lib.create({"id": ID, "title": "A"})
    line = {"text": "um dois três", "start": 1.0, "end": 9.0, "words": []}
    lib.write_timing(ID, {"source": "linha", "offset": 0.0, "lines": [line]})
    assert lib.read_timing(ID)["lines"][0]["words"] == []  # sem melodia não há o que medir
    # canta de 1,0 a 3,0 s (quadros de 0,5 s com nota); o resto do trecho é pausa
    (lib.dir(ID) / "melody.json").write_text(json.dumps({"hop": 0.5, "midi": [None, None, 60, 60, 60, 60, None, None, None, None]}))
    lib.write_timing(ID, {"source": "linha", "offset": 0.0, "lines": [line]})
    got = lib.read_timing(ID)["lines"][0]
    assert [w["text"] for w in got["words"]] == ["um", " dois", " três"]
    assert got["start"] == 1.0 and got["end"] == 3.0
    # o que a pessoa ajustou à mão não é mexido
    mine = line | {"words": [{"text": "um", "start": 5.0, "end": 8.0, "probability": 1}]}
    lib.write_timing(ID, {"source": "linha", "offset": 0.0, "lines": [mine]})
    assert lib.read_timing(ID)["lines"][0] == mine
