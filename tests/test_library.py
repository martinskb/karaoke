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
