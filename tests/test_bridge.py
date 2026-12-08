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
    assert dispatch.claim()[0] == ID and dispatch.busy(ID)
    assert dispatch.claim() is None
    clock.now = 601
    assert not dispatch.busy(ID)
    assert dispatch.claim()[0] == ID


def test_restart_puts_unfinished_songs_back(env):
    _, lib, dispatch, _ = env
    lib.update(ID, state="separando")
    dispatch.start()
    assert dispatch.claim()[0] == ID


def test_song_only_appears_complete(env):
    client, lib, dispatch, _ = env
    dispatch.add(ID)
    job = client.post("/api/computador/pegar").json()
    assert job["meta"]["id"] == ID
    client.headers["X-Reserva"] = job["token"]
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
    client.headers["X-Reserva"] = dispatch.claim()[1]
    clock.now = 601  # computador sumiu; a música é apagada
    assert client.delete(f"/api/songs/{ID}").status_code == 200
    assert client.put(f"/api/computador/{ID}/arquivo/lead.flac", content=b"x").status_code == 410
    assert client.post(f"/api/computador/{ID}/pronto", json=DONE).status_code == 410
    assert lib.list() == []


@pytest.mark.parametrize("name", ["meta.json", "..%2Fmeta.json", "x.flac"])
def test_only_the_five_files_can_be_written(env, name):
    client, _, dispatch, _ = env
    dispatch.add(ID)
    client.headers["X-Reserva"] = dispatch.claim()[1]
    assert client.put(f"/api/computador/{ID}/arquivo/{name}", content=b"x").status_code in (404, 405, 422)  # nada é gravado


def test_computer_routes_need_the_key(env):
    client, _, _, _ = env
    assert client.post("/api/computador/pegar", headers={"Authorization": ""}).status_code == 403


def claimed(client):
    job = client.post("/api/computador/pegar").json()
    client.headers["X-Reserva"] = job["token"]
    return job


def test_heartbeat_cannot_declare_a_song_ready(env):
    client, lib, dispatch, _ = env
    dispatch.add(ID)
    claimed(client)
    for state in ("pronta", "erro", "sem_letra"):
        assert client.post(f"/api/computador/{ID}/vivo", json={"state": state}).status_code == 422
    assert lib.get(ID)["state"] == "fila"


def test_late_result_does_not_overwrite_new_lyrics(env):
    client, lib, dispatch, clock = env
    dispatch.add(ID)
    claimed(client)
    old = client.headers["X-Reserva"]
    clock.now = 601  # sem rede; enquanto isso a letra é trocada
    client.put(f"/api/songs/{ID}/lyrics", json={"synced": None, "plain": "nova", "name": "n", "language": "pt"})
    assert client.post(f"/api/computador/{ID}/pronto", json=DONE).status_code == 410
    assert lib.get(ID)["lyrics"]["plain"] == "nova"
    claimed(client)
    assert client.headers["X-Reserva"] != old


def test_stale_timing_is_not_kept_when_the_result_is_not_ready(env):
    client, lib, dispatch, _ = env
    dispatch.add(ID)
    claimed(client)
    client.put(f"/api/computador/{ID}/arquivo/timing.json", content=b"{}")
    client.post(f"/api/computador/{ID}/pronto", json=DONE | {"state": "sem_letra"})
    assert not (lib.dir(ID) / "timing.json").exists()


def test_a_job_that_keeps_failing_stops(env):
    _, lib, dispatch, clock = env
    dispatch.add(ID)
    for _ in range(3):
        assert dispatch.claim()
        clock.now += 601
    assert dispatch.claim() is None and dispatch.pending() == 0
    assert lib.get(ID)["state"] == "erro"


def test_status_tells_whether_the_computer_is_there(env):
    client, _, _, clock = env
    assert client.get("/api/status").json()["computer"] is False
    client.post("/api/computador/pegar")
    assert client.get("/api/status").json() == {"computer": True, "you": "127.0.0.1"}
    clock.now = 31
    assert client.get("/api/status").json()["computer"] is False


NEW = "zzzzzzzzzzz"
IMPORT = {"id": NEW, "title": "Antiga", "channel": "C", "duration": 90, "language": "en"}


def test_a_ready_song_can_be_brought_in_once(env):
    client, lib, _, clock = env
    client.headers["X-Reserva"] = client.post("/api/computador/importar", json=IMPORT).json()["token"]
    client.put(f"/api/computador/{NEW}/arquivo/timing.json", content=b'{"lines": []}')
    assert lib.get(NEW)["state"] == "fila"
    client.post(f"/api/computador/{NEW}/pronto", json=DONE)
    assert (lib.get(NEW)["state"], lib.get(NEW)["title"], lib.get(NEW)["art"]) == ("pronta", "Antiga", "a")
    assert client.post("/api/computador/importar", json=IMPORT).status_code == 409


def test_an_interrupted_import_can_be_retried(env):
    client, _, _, clock = env
    client.post("/api/computador/importar", json=IMPORT)
    assert client.post("/api/computador/importar", json=IMPORT).status_code == 409  # ainda reservada
    clock.now = 601
    assert client.post("/api/computador/importar", json=IMPORT).status_code == 200
    assert client.post("/api/computador/importar", json=IMPORT | {"id": "../etc"}).status_code == 422
