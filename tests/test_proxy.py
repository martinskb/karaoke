import httpx
from fastapi.testclient import TestClient

from karaoke.proxy import create_proxy


def build(handler):
    seen = []

    def record(request):
        seen.append(request)
        return handler(request)

    app = create_proxy("http://ponte:8000", "segredo", transport=httpx.MockTransport(record))
    return TestClient(app, base_url="http://127.0.0.1:8000"), seen


def test_forwards_with_the_key_that_never_reaches_the_browser():
    client, seen = build(lambda r: httpx.Response(206, content=b"abc", headers={"Content-Type": "audio/flac", "Content-Range": "bytes 0-2/9"}))
    got = client.get("/api/songs/x/audio/lead?y=1", headers={"Range": "bytes=0-2", "Authorization": "Bearer outra"})
    assert (got.status_code, got.content, got.headers["Content-Range"]) == (206, b"abc", "bytes 0-2/9")
    sent = seen[0]
    assert str(sent.url) == "http://ponte:8000/api/songs/x/audio/lead?y=1"
    assert (sent.headers["Authorization"], sent.headers["Range"]) == ("Bearer segredo", "bytes=0-2")
    assert "segredo" not in str(got.headers) and b"segredo" not in got.content


def test_other_sites_cannot_use_it():
    client, seen = build(lambda r: httpx.Response(200, json={}))
    assert client.post("/api/queue", json={}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/songs", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/api/computador/pegar").status_code == 404
    assert client.post("/api/%2e/computador/pegar").status_code == 404
    assert seen == []


def test_bridge_down_and_local_pages():
    def down(request):
        raise httpx.ConnectError("off")

    client, _ = build(down)
    got = client.get("/api/songs")
    assert (got.status_code, got.json()["detail"]) == (502, "Sem conexão com o karaokê.")
    assert "import" in client.get("/app.js").text
