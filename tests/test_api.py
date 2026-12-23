import pytest
from fastapi.testclient import TestClient

from karaoke.app import create_app
from karaoke.library import Library
from karaoke.queue import Queue

ID = "abcdefghijk"
SONG = {"id": ID, "title": "T", "channel": "C", "duration": 100, "language": "pt"}


class FakeJobs:
    def __init__(self, lib):
        self.lib, self.added, self.running = lib, [], set()

    def add(self, id):
        self.added.append(id)

    def listen(self, id, wait=0):
        pass

    def listening(self, id):
        return False

    def busy(self, id):
        return id in self.running


@pytest.fixture
def env(tmp_path):
    lib = Library(tmp_path)
    jobs = FakeJobs(lib)
    app = create_app(lib, jobs, Queue(tmp_path / "queue.json"))
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000)), lib, jobs


def test_add_twice_is_one_song_one_job(env):
    client, lib, jobs = env
    client.post("/api/songs", json=SONG)
    assert client.post("/api/songs", json=SONG).status_code == 200
    assert (len(lib.list()), jobs.added) == (1, [ID])


@pytest.mark.parametrize("change", [{"duration": 901}, {"id": ".."}, {"language": "xx; rm"}])
def test_rejects_bad_song(env, change):
    client, lib, _ = env
    assert client.post("/api/songs", json=SONG | change).status_code == 422
    assert lib.list() == []


def test_foreign_origin_and_host_are_blocked(env):
    client, _, _ = env
    assert client.post("/api/songs", json=SONG, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/songs", headers={"Host": "evil.example"}).status_code == 400


def test_delete_while_busy_is_409(env):
    client, lib, jobs = env
    client.post("/api/songs", json=SONG)
    jobs.running.add(ID)
    assert client.delete(f"/api/songs/{ID}").status_code == 409
    jobs.running.clear()
    assert client.delete(f"/api/songs/{ID}").status_code == 200
    assert lib.list() == []


def test_unknown_song_is_404(env):
    client, _, _ = env
    for url in (f"/api/songs/{ID}/timing", f"/api/songs/{ID}/audio/lead", "/api/songs/zz/timing"):
        assert client.get(url).status_code == 404


def test_timing_roundtrip_and_validation(env):
    client, _, _ = env
    client.post("/api/songs", json=SONG)
    timing = {"source": "linha", "offset": 0.5, "lines": [{"text": "a", "start": 1, "end": 2, "words": []}]}
    assert client.put(f"/api/songs/{ID}/timing", json=timing).status_code == 200
    assert client.get(f"/api/songs/{ID}/timing").json()["offset"] == 0.5
    assert client.put(f"/api/songs/{ID}/timing", json={"offset": "x"}).status_code == 422
    # quem canta: números de 0 a 5, no máximo seis
    line = timing["lines"][0]
    assert client.put(f"/api/songs/{ID}/timing", json=timing | {"lines": [line | {"singers": [0, 3]}]}).status_code == 200
    assert client.get(f"/api/songs/{ID}/timing").json()["lines"][0]["singers"] == [0, 3]
    for bad in ([6], [-1], [0] * 7, ["x"]):
        assert client.put(f"/api/songs/{ID}/timing", json=timing | {"lines": [line | {"singers": bad}]}).status_code == 422


def test_new_lyrics_are_saved_and_requeued(env):
    client, lib, jobs = env
    client.post("/api/songs", json=SONG)
    body = {"synced": None, "plain": "um\ndois", "name": "colada", "language": "en"}
    assert client.put(f"/api/songs/{ID}/lyrics", json=body).status_code == 200
    assert (lib.get(ID)["lyrics"]["plain"], lib.get(ID)["language"], jobs.added) == ("um\ndois", "en", [ID, ID])
    assert client.put(f"/api/songs/{ID}/lyrics", json=body | {"plain": "  "}).status_code == 422


def test_new_lyrics_drop_old_timing_so_it_realigns(env):
    client, lib, _ = env
    client.post("/api/songs", json=SONG)
    lib.write_timing(ID, {"offset": 1.0})
    client.put(f"/api/songs/{ID}/lyrics", json={"synced": None, "plain": "um", "name": "x", "language": "pt"})
    assert lib.read_timing(ID) is None


def test_melody_404_then_200(env):
    client, lib, _ = env
    client.post("/api/songs", json=SONG)
    assert client.get(f"/api/songs/{ID}/melody").status_code == 404
    (lib.dir(ID) / "melody.json").write_text('{"hop": 0.02, "midi": [null, 60]}')
    assert client.get(f"/api/songs/{ID}/melody").json()["midi"] == [None, 60]


def test_rename_song(env):
    client, lib, _ = env
    client.post("/api/songs", json=SONG)
    assert client.put(f"/api/songs/{ID}/title", json={"title": "  Let It Rip "}).status_code == 200
    assert lib.get(ID)["title"] == "Let It Rip"
    assert client.put(f"/api/songs/{ID}/title", json={"title": "   "}).status_code == 422
