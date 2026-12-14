import json
import os

import pytest
from starlette.testclient import TestClient

from mcp_letras.server import build_app, check_bind
from mcp_letras.store import Store, StoreError

ID = "abcdefghijk"
TOKEN = "t" * 40
H = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json, text/event-stream",
     "Content-Type": "application/json"}


@pytest.fixture
def root(tmp_path):
    songs = tmp_path / "songs"
    (songs / ID).mkdir(parents=True)
    meta = {"id": ID, "title": "Teste", "state": "pronta", "language": "pt",
            "lyrics": {"synced": "[00:01.00]velha", "plain": "velha", "name": "x"}}
    (songs / ID / "meta.json").write_text(json.dumps(meta))
    (songs / ID / "timing.json").write_text(json.dumps({"lines": [{"text": "velha", "start": 1, "end": 2, "words": []}]}))
    return songs


def test_list_and_read(root):
    store = Store(root)
    assert store.list_songs()[0]["id"] == ID
    got = store.read_lyrics(ID)
    assert got["plain"] == "velha" and got["screen_lines"] == ["velha"]


@pytest.mark.parametrize("bad", ["../x", "..", "/etc", "abcdefghijk/../x", "a" * 12, "", "abc/defghi"])
def test_bad_ids_blocked(root, bad):
    store = Store(root)
    for call in (store.read_lyrics, lambda i: store.update_lyrics(i, "x")):
        with pytest.raises(StoreError):
            call(bad)


def test_symlink_out_blocked(root, tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    (outside / "meta.json").write_text(json.dumps({"title": "segredo"}))
    os.symlink(outside, root / "linkLINK123")
    store = Store(root)
    with pytest.raises(StoreError):
        store.read_lyrics("linkLINK123")
    assert all(s["id"] != "linkLINK123" for s in store.list_songs())


def test_symlinked_file_blocked(root, tmp_path):
    secret = tmp_path / "segredo.json"
    secret.write_text(json.dumps({"title": "segredo"}))
    (root / ID / "meta.json").unlink()
    os.symlink(secret, root / ID / "meta.json")
    with pytest.raises(StoreError):
        Store(root).read_lyrics(ID)


def test_update_backs_up_and_leaves_timing(root):
    timing_before = (root / ID / "timing.json").read_bytes()
    meta_before = (root / ID / "meta.json").read_bytes()
    result = Store(root).update_lyrics(ID, "nova letra")
    assert (root / ID / "timing.json").read_bytes() == timing_before
    assert (root / ID / result["backup"]).read_bytes() == meta_before
    meta = json.loads((root / ID / "meta.json").read_text())
    assert meta["lyrics"]["plain"] == "nova letra" and meta["lyrics"]["synced"] == "[00:01.00]velha"
    assert meta["title"] == "Teste" and result["timing_changed"] is False


def test_update_rejects_empty(root):
    with pytest.raises(StoreError):
        Store(root).update_lyrics(ID, "  ")


def test_bind_only_tailnet():
    assert check_bind("100.101.102.103")
    assert check_bind("127.0.0.1")
    for bad in ("0.0.0.0", "192.168.3.69", "8.8.8.8", "::"):
        with pytest.raises(SystemExit):
            check_bind(bad)


def rpc(client, method, params=None, headers=H):
    return client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_http_auth_and_tools(root):
    with TestClient(build_app(Store(root), TOKEN, ["testserver"])) as client:
        assert rpc(client, "tools/list", headers={k: v for k, v in H.items() if k != "Authorization"}).status_code == 401
        assert rpc(client, "tools/list", headers={**H, "Authorization": "Bearer errado"}).status_code == 401
        assert client.get("/", headers={**H, "Host": "evil.example"}).status_code in (404, 421)
        assert rpc(client, "tools/list", headers={**H, "Host": "evil.example"}).status_code == 421
        assert client.get("/", headers=H).status_code == 404
        assert client.get("/sse", headers=H).status_code == 404
        listed = rpc(client, "tools/list")
        assert listed.status_code == 200
        assert sorted(t["name"] for t in listed.json()["result"]["tools"]) == ["add_timing_line", "delete_timing_line", "list_songs", "read_lyrics", "read_timing", "set_line_singer", "update_lyrics", "update_timing_text"]
        called = rpc(client, "tools/call", {"name": "read_lyrics", "arguments": {"song_id": "../../etc"}})
        assert called.json()["result"]["isError"] is True
        ok = rpc(client, "tools/call", {"name": "list_songs", "arguments": {}})
        assert ID in json.dumps(ok.json())


def test_update_keeps_owner_and_mode(root):
    before = (root / ID / "meta.json").stat()
    result = Store(root).update_lyrics(ID, "outra")
    after = (root / ID / "meta.json").stat()
    assert (after.st_uid, after.st_gid, after.st_mode) == (before.st_uid, before.st_gid, before.st_mode)
    assert (root / ID / result["backup"]).stat().st_uid == before.st_uid
