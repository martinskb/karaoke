import pytest
from fastapi.testclient import TestClient

from karaoke import lyrics as lyrics_mod
from karaoke import guest as guest_mod
from karaoke.app import create_app
from karaoke.library import Library
from karaoke.queue import Queue

ID = "abcdefghijk"
LAN = {"ip": "192.168.3.2", "port": 8000}
VIDEO = {"id": ID, "title": "Do servidor", "channel": "C", "duration": 100}


class FakeJobs:
    def __init__(self):
        self.added = []

    def add(self, id):
        self.added.append(id)

    def busy(self, id):
        return False

    def pending(self):
        return len(self.added)


@pytest.fixture
def env(tmp_path, monkeypatch):
    lib, jobs = Library(tmp_path / "songs"), FakeJobs()
    app = create_app(lib, jobs, Queue(tmp_path / "queue.json"), lan=LAN)
    monkeypatch.setattr(guest_mod.youtube, "info", lambda id: VIDEO | {"id": id})
    monkeypatch.setattr(guest_mod.youtube, "search", lambda q: [VIDEO])
    monkeypatch.setattr(lyrics_mod, "search_lyrics", lambda q, timeout=20: [])  # sem rede nos testes

    host = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000))
    valid = host.post("/api/room").json()["url"].split("c=")[1]

    def client(ip="192.168.3.50", code=valid):
        c = TestClient(app, base_url="http://192.168.3.2:8000", client=(ip, 5000))
        if code:
            c.get(f"/entrar?c={code}", follow_redirects=False)
        return c

    return client, host, lib, jobs


@pytest.mark.parametrize("code", [None, "errado"])
def test_without_the_session_code_nothing_opens(env, code):
    client, _, _, _ = env
    assert client(code=code).get("/api/queue").status_code == 403


@pytest.mark.parametrize("method,path", [
    ("get", "/api/songs"), ("delete", f"/api/songs/{ID}"), ("get", f"/api/songs/{ID}/audio/lead"),
    ("get", "/docs"), ("get", "/openapi.json"), ("get", "/"), ("get", "/app.js"), ("get", "/api/room"),
    ("get", "/fonts/../index.html"), ("put", f"/api/songs/{ID}/timing"),
])
def test_guest_is_denied_by_default(env, method, path):
    client, _, _, _ = env
    assert getattr(client(), method)(path).status_code == 403


@pytest.mark.parametrize("path", ["/celular.html", "/celular.js", "/celular.css", "/palette.js", "/title.js"])
def test_the_phone_page_gets_every_file_it_needs(env, path):
    client, _, _, _ = env
    assert client().get(path).status_code == 200


def test_guest_sees_if_the_computer_is_on_but_no_address(env):
    client, host, _, _ = env
    assert client().get("/api/status").json() == {"computer": True}
    assert host.get("/api/status").json() == {"computer": True, "you": "127.0.0.1"}


def test_forwarded_header_does_not_make_a_host(env):
    client, _, _, _ = env
    assert client().get("/api/songs", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403


def test_queue_uses_server_metadata_and_shares_one_preparation(env):
    client, host, lib, jobs = env
    bia, leo = client(), client("192.168.3.51")
    assert bia.post("/api/queue", json={"song_id": ID, "name": "Bia", "title": "mentira"}).status_code == 200
    assert leo.post("/api/queue", json={"song_id": ID, "name": "Leo"}).status_code == 200
    assert lib.get(ID)["title"] == "Do servidor" and jobs.added == [ID]
    got = leo.get("/api/queue").json()
    assert [(i["name"], i["mine"], i["title"]) for i in got] == [("Bia", False, "Do servidor"), ("Leo", True, "Do servidor")]
    assert leo.delete(f"/api/queue/{got[0]['item']}").status_code == 404
    assert leo.delete(f"/api/queue/{got[1]['item']}").status_code == 200
    host.delete(f"/api/songs/{ID}")
    assert host.get("/api/queue").json() == []


@pytest.mark.parametrize("body", [{"song_id": "..", "name": "Bia"}, {"song_id": ID, "name": "   "}, {"song_id": ID, "name": "x" * 31}])
def test_bad_queue_input(env, body):
    client, _, _, _ = env
    assert client().post("/api/queue", json=body).status_code == 422


def test_long_video_is_refused_and_leaves_no_trace(env, monkeypatch):
    client, host, lib, _ = env
    monkeypatch.setattr(guest_mod.youtube, "info", lambda id: VIDEO | {"duration": 901})
    assert client().post("/api/queue", json={"song_id": ID, "name": "Bia"}).status_code == 422
    assert lib.list() == [] and host.get("/api/queue").json() == []


def test_search_rate_limit(env):
    client, _, _, _ = env
    bia = client()
    codes = [bia.get("/api/search?q=x").status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


def test_foreign_origin_is_still_blocked(env):
    client, _, _, _ = env
    r = client().post("/api/queue", json={"song_id": ID, "name": "Bia"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_room_only_in_lan_mode(env, tmp_path):
    _, host, _, _ = env
    room = host.get("/api/room").json()
    assert room["url"].startswith("http://192.168.3.2:8000/entrar?c=") and room["qr"].startswith("data:image/svg")


def test_new_cookies_do_not_buy_new_queue_slots(env):
    client, _, _, _ = env
    codes = [client().post("/api/queue", json={"song_id": ID, "name": "Bia"}).status_code for _ in range(4)]
    assert codes == [200] * 3 + [409]


def test_guest_cannot_keep_preparing_new_songs(env):
    client, host, _, jobs = env
    bia, codes = client(), []
    for n in range(guest_mod.NEW_SONGS_PER_HOUR + 1):
        r = bia.post("/api/queue", json={"song_id": f"abcdefghij{n}", "name": "Bia"})
        codes.append(r.status_code)
        if r.status_code == 200:
            bia.delete(f"/api/queue/{r.json()['item']}")
    assert codes == [200] * guest_mod.NEW_SONGS_PER_HOUR + [429]
    assert len(jobs.added) == guest_mod.NEW_SONGS_PER_HOUR
    assert host.post("/api/queue", json={"song_id": "zzzzzzzzzzz", "name": "Eu"}).status_code == 200


def test_turning_the_qr_off_kicks_everyone_and_a_new_one_has_another_code(env):
    client, host, _, _ = env
    bia = client()
    old = host.get("/api/room").json()["url"]
    assert bia.get("/api/queue").status_code == 200
    host.delete("/api/room")
    assert host.get("/api/room").json() == {"open": False, "off": True}
    assert bia.get("/api/queue").status_code == 403
    new = host.post("/api/room").json()["url"]
    assert new != old and bia.get("/api/queue").status_code == 403


def test_qr_expires(env, monkeypatch):
    client, host, _, _ = env
    bia = client()
    monkeypatch.setattr(guest_mod.time, "time", lambda: 4_000_000_000)
    assert bia.get("/api/queue").status_code == 403
    assert host.get("/api/room").json() == {"open": False, "off": False}


def test_guest_cannot_turn_the_qr_on_or_off(env):
    client, _, _, _ = env
    assert client().post("/api/room").status_code == 403
    assert client().delete("/api/room").status_code == 403


def test_with_a_key_loopback_alone_is_not_the_host(tmp_path):
    app = create_app(Library(tmp_path / "s"), FakeJobs(), Queue(tmp_path / "q.json"), lan=LAN, key="chave-longa")

    def get(ip, token=None):
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=(ip, 5000))
        return c.get("/api/songs", headers={"Authorization": f"Bearer {token}"} if token else {}).status_code

    assert get("127.0.0.1") == 403
    assert get("127.0.0.1", "errada") == 403
    assert get("127.0.0.1", "chave-longa") == 200
    assert get("192.168.3.50", "chave-longa") == 200


def test_invite_cookie_survives_a_link_opened_by_the_camera(env):
    # "strict" não é enviado no redirecionamento de um link vindo de outro app: o celular levava 403
    client, host, _, _ = env
    url = host.get("/api/room").json()["url"]
    path = url[url.index("/entrar"):] + "&tela=sala"
    cookies = client(code=None).get(path, follow_redirects=False).headers.get_list("set-cookie")
    assert len(cookies) == 2 and all("samesite=lax" in c.lower() for c in cookies)


def test_finished_download_leaves_the_list_and_frees_the_slot(env):
    client, host, lib, _ = env
    bia = client()
    assert bia.post("/api/queue", json={"song_id": ID, "name": "Bia"}).status_code == 200
    assert len(bia.get("/api/queue").json()) == 1
    lib.update(ID, state="pronta")
    assert bia.get("/api/queue").json() == []
    # pedir o que já está pronto não ocupa vaga
    for _ in range(5):
        assert bia.post("/api/queue", json={"song_id": ID, "name": "Bia"}).json()["item"] is None
    assert host.get("/api/queue").json() == []


def test_guest_edits_only_the_lyrics_of_songs_they_brought(env):
    client, host, lib, _ = env
    mine, other = "novanovanov", ID
    lib.create(VIDEO | {"language": "pt", "state": "pronta"})  # já estava no karaokê
    bia, caio = client(), client(ip="192.168.3.51")
    assert bia.post("/api/queue", json={"song_id": mine, "name": "Bia"}).status_code == 200
    lib.update(mine, state="pronta")
    body = {"source": "ouvida", "offset": 0, "lines": []}
    for id in (mine, other):
        lib.write_timing(id, body)
    assert [s["id"] for s in bia.get("/api/editaveis").json()] == [mine]
    assert bia.put(f"/api/songs/{mine}/timing", json=body).status_code == 200
    # pedir uma música que já existia não dá direito de editar
    bia.post("/api/queue", json={"song_id": other, "name": "Bia"})
    assert bia.get(f"/api/songs/{other}/timing").status_code == 403
    assert bia.put(f"/api/songs/{other}/timing", json=body).status_code == 403
    assert caio.get("/api/editaveis").json() == []
    assert caio.put(f"/api/songs/{mine}/timing", json=body).status_code == 403
    # continua sem poder apagar nem renomear, e o endereço de quem trouxe não aparece
    assert bia.delete(f"/api/songs/{mine}").status_code == 403
    assert "192.168.3.50" not in host.get("/api/songs").text
    assert host.put(f"/api/songs/{other}/timing", json=body).status_code == 200


def test_only_the_host_changes_the_cover_and_everyone_sees_it(env):
    client, host, lib, _ = env
    lib.create(VIDEO | {"language": "pt", "state": "pronta"})
    jpeg = b"\xff\xd8\xff\xe0" + b"x" * 100
    assert host.put(f"/api/songs/{ID}/art", content=b"<svg onload=alert(1)>").status_code == 422
    assert host.put(f"/api/songs/{ID}/art", content=jpeg + b"x" * 4_000_000).status_code == 413
    assert host.put(f"/api/songs/{ID}/art", content=jpeg).status_code == 200
    bia = client()
    assert bia.put(f"/api/songs/{ID}/art", content=jpeg).status_code == 403
    got = bia.get(lib.get(ID)["art"])
    assert got.content == jpeg and got.headers["content-type"] == "image/jpeg"
    assert got.headers["x-content-type-options"] == "nosniff"
