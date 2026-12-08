import hashlib

import pytest
from fastapi.testclient import TestClient

from karaoke.app import create_app
from karaoke.bridge import Dispatch
from karaoke.library import Library
from karaoke.queue import Queue

ID = "abcdefghijk"
KEY = "chave-longa"
META = {"id": ID, "title": "T", "channel": "C", "duration": 100, "language": "pt", "state": "fila",
        "error": None, "lyrics": None, "art": None}
DONE = {"state": "pronta", "error": None, "lyrics": None, "art": "a"}


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def env(tmp_path):
    lib, clock = Library(tmp_path / "songs"), Clock()
    lib.create(META)
    dispatch = Dispatch(lib, lease=600, clock=clock)
    app = create_app(lib, dispatch, Queue(tmp_path / "q.json"), key=KEY)
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000),
                        headers={"Authorization": f"Bearer {KEY}"})
    return client, lib, dispatch, clock


def test_a_job_goes_to_one_computer_until_the_lease_runs_out(env):
    _, _, dispatch, clock = env
    dispatch.add(ID)
    assert dispatch.claim() == ID and dispatch.busy(ID)
    assert dispatch.claim() is None
    clock.now = 601
    assert not dispatch.busy(ID)
    assert dispatch.claim() == ID


def test_restart_puts_unfinished_songs_back(env):
    _, lib, dispatch, _ = env
    lib.update(ID, state="separando")
    dispatch.start()
    assert dispatch.claim() == ID


def test_song_only_appears_complete(env):
    client, lib, dispatch, _ = env
    dispatch.add(ID)
    assert client.post("/api/computador/pegar").json()["meta"]["id"] == ID
    assert client.post(f"/api/computador/{ID}/vivo", json={"state": "separando"}).status_code == 200
    assert lib.get(ID)["state"] == "separando"
    assert client.put(f"/api/computador/{ID}/arquivo/lead.flac", content=b"voz").status_code == 200
    head = client.head(f"/api/computador/{ID}/arquivo/lead.flac")
    assert head.headers["X-Sha256"] == hashlib.sha256(b"voz").hexdigest()
    assert not (lib.dir(ID) / "lead.flac").exists()
    assert client.post(f"/api/computador/{ID}/pronto", json=DONE).status_code == 200
    assert (lib.dir(ID) / "lead.flac").read_bytes() == b"voz"
    assert lib.get(ID)["state"] == "pronta" and not dispatch.busy(ID)
    assert client.post("/api/computador/pegar").status_code == 204


def test_result_for_a_deleted_or_unclaimed_song_is_thrown_away(env):
    client, lib, dispatch, clock = env
    assert client.post(f"/api/computador/{ID}/pronto", json=DONE).status_code == 410
    dispatch.add(ID)
    dispatch.claim()
    clock.now = 601  # computador sumiu; a música é apagada
    assert client.delete(f"/api/songs/{ID}").status_code == 200
    assert client.put(f"/api/computador/{ID}/arquivo/lead.flac", content=b"x").status_code == 410
    assert client.post(f"/api/computador/{ID}/pronto", json=DONE).status_code == 410
    assert lib.list() == []


@pytest.mark.parametrize("name", ["meta.json", "..%2Fmeta.json", "x.flac"])
def test_only_the_five_files_can_be_written(env, name):
    client, _, dispatch, _ = env
    dispatch.add(ID)
    dispatch.claim()
    assert client.put(f"/api/computador/{ID}/arquivo/{name}", content=b"x").status_code in (404, 405, 422)  # nada é gravado


def test_computer_routes_need_the_key(env):
    client, _, _, _ = env
    assert client.post("/api/computador/pegar", headers={"Authorization": ""}).status_code == 403
