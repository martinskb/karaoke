import subprocess

import pytest
from fastapi.testclient import TestClient

from karaoke import compact, guest
from karaoke.app import create_app
from karaoke.bridge import Dispatch
from karaoke.jobs import Jobs
from karaoke.library import Library
from karaoke.queue import Queue

ID = "abcdefghijk"
KEY = "chave-longa"
LAN = {"ip": "192.168.3.69", "port": 8420}
META = {"id": ID, "title": "T", "channel": "C", "duration": 100, "language": "pt", "state": "pronta",
        "error": None, "lyrics": None, "art": None}


@pytest.fixture
def env(tmp_path):
    lib = Library(tmp_path / "songs")
    lib.create(META)
    dispatch = Dispatch(lib)
    app = create_app(lib, dispatch, Queue(tmp_path / "q.json"), lan=LAN, key=KEY)

    def client(**headers):
        return TestClient(app, base_url="http://192.168.3.69:8420", client=("192.168.3.50", 5000), headers=headers)

    host = client(Authorization=f"Bearer {KEY}")
    tv = client()
    assert tv.get(f"/entrar-tv?k={guest.tv_key(KEY)}&tela=sala", follow_redirects=False).status_code == 303
    return host, tv, client, lib, dispatch


def phone(host, client, screen):
    url = host.post(f"/api/room?tela={screen}").json()["url"]
    guest_client = client()
    guest_client.get(url, follow_redirects=False)
    return guest_client


def ask(c, name="Ana", query=""):
    return c.post(f"/api/queue{query}", json={"song_id": ID, "name": name})


def test_tv_plays_and_skips_but_cannot_change_the_library(env):
    host, tv, client, lib, _ = env
    (lib.dir(ID) / "tv.m4a").write_bytes(b"x")
    assert tv.get("/api/songs").status_code == 200
    assert tv.get(f"/api/songs/{ID}/audio/tv").headers["content-type"] == "audio/mp4"
    assert tv.get("/api/status").status_code == 200
    item = ask(host, query="?tela=sala").json()["item"]
    assert tv.delete(f"/api/queue/{item}?tela=sala").status_code == 200
    assert tv.delete(f"/api/songs/{ID}").status_code == 403
    assert tv.put(f"/api/songs/{ID}/title", json={"title": "x"}).status_code == 403
    assert tv.post("/api/computador/pegar").status_code == 403
    assert tv.delete("/api/room").status_code == 403


def test_wrong_tv_key_is_refused(env):
    _, _, client, _, _ = env
    stranger = client()
    assert stranger.get("/entrar-tv?k=errada&tela=sala", follow_redirects=False).status_code == 403
    assert stranger.get("/api/songs").status_code == 403
    # a chave da TV não vale como chave da casa
    assert client(Authorization=f"Bearer {guest.tv_key(KEY)}").get("/api/songs").status_code == 403


def test_each_screen_has_its_own_queue(env):
    host, tv, client, _, _ = env
    sala = phone(host, client, "sala")
    assert ask(sala).status_code == 200
    assert len(tv.get("/api/queue?tela=sala").json()) == 1
    assert tv.get("/api/queue?tela=quarto").json() == []
    assert host.get("/api/queue").json() == []
    assert len(sala.get("/api/queue").json()) == 1
    assert sala.get("/api/status").json()["screen"] == "sala"
    # ler o QR do computador tira o celular da fila da sala
    sala.get(host.get("/api/room").json()["url"], follow_redirects=False)
    assert sala.get("/api/queue").json() == []


def test_tv_opens_an_expired_invite_but_not_one_the_host_turned_off(env):
    host, tv, _, _, _ = env
    first = tv.post("/api/room?tela=sala").json()
    assert first["open"] and "tela=sala" in first["url"]
    assert tv.post("/api/room?tela=sala").json()["url"] == first["url"]  # não derruba quem já entrou
    host.delete("/api/room")
    assert tv.post("/api/room?tela=sala").json() == {"open": False, "off": True}


def test_ready_song_without_tv_audio_goes_back_to_the_computer(env):
    *_, lib, dispatch = env
    lib.write_timing(ID, {"source": "linha", "offset": 0, "lines": []})
    dispatch.start()
    assert dispatch.claim()[0] == ID
    assert lib.get(ID)["state"] == "pronta"


def test_compact_mixes_two_small_files(tmp_path):
    for name in ("instrumental", "backing", "lead"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", tmp_path / f"{name}.flac"],
                       check=True)
    compact.make(tmp_path)
    assert (tmp_path / "tv.m4a").stat().st_size and (tmp_path / "guia.m4a").stat().st_size
    assert not list(tmp_path.glob("*.parte"))


def ready_song(lib, id):
    lib.create(META | {"id": id})
    lib.write_timing(id, {"source": "linha", "offset": 0, "lines": []})


def test_audio_refresh_never_blocks_or_delays_a_new_request(env):
    *_, lib, dispatch = env
    lib.write_timing(ID, {"source": "linha", "offset": 0, "lines": []})
    dispatch.start()
    assert dispatch.pending() == 0  # não conta no limite de pedidos
    lib.create(META | {"id": "novanovanov", "state": "fila"})
    dispatch.add("novanovanov")
    assert dispatch.claim()[0] == "novanovanov"


def test_failed_refresh_keeps_the_song_ready(env):
    *_, lib, dispatch = env
    lib.write_timing(ID, {"source": "linha", "offset": 0, "lines": []})
    dispatch.start()
    _, token = dispatch.claim()
    dispatch.finish(ID, token, {"state": "erro", "error": "x", "lyrics": None, "art": None})
    assert lib.get(ID)["state"] == "pronta" and lib.get(ID)["error"] is None


def test_tv_cannot_remove_from_another_screen(env):
    host, tv, *_ = env
    item = ask(host, query="?tela=quarto").json()["item"]
    assert tv.delete(f"/api/queue/{item}?tela=sala").status_code == 404
    assert len(host.get("/api/queue?tela=quarto").json()) == 1


def test_tv_works_with_only_the_computer(tmp_path):
    lib = Library(tmp_path / "songs")
    lib.create(META)
    app = create_app(lib, Dispatch(lib), Queue(tmp_path / "q.json"), lan=LAN, tv_secret="segredo-do-pc")
    stick = TestClient(app, base_url="http://192.168.3.69:8420", client=("192.168.3.50", 5000))
    link = f"/entrar-tv?k={guest.tv_key('segredo-do-pc')}&tela=sala"
    assert stick.get(link, follow_redirects=False).status_code == 303
    assert stick.get("/api/songs").status_code == 200
    assert stick.delete(f"/api/songs/{ID}").status_code == 403
    # o próprio computador continua mandando sem chave nenhuma
    host = TestClient(app, base_url="http://127.0.0.1:8420", client=("127.0.0.1", 5000))
    assert host.get("/api/room").status_code == 200


def test_old_ready_song_gets_tv_audio_with_only_the_computer(tmp_path, monkeypatch):
    lib = Library(tmp_path / "songs")
    lib.create(META)
    (lib.dir(ID) / "melody.json").write_text("{}")
    jobs = Jobs(lib)
    monkeypatch.setattr(jobs, "_loop", lambda: None)
    jobs.start()
    assert jobs.busy(ID)
