import json
import re

import pytest
from fastapi.testclient import TestClient

from karaoke.app import create_app
from karaoke.bridge import Dispatch
from karaoke.library import Library
from karaoke.queue import Queue
from karaoke.songs_mcp import mcp_key

ID, KEY = "abcdefghijk", "chave-longa"


def line(text, start, end, singers=()):
    words = text.split()
    step = (end - start) / len(words)
    return {"text": text, "start": start, "end": end, "singers": list(singers), "words": [
        {"text": (" " if i else "") + w, "start": start + i * step, "end": start + (i + 1) * step, "probability": 0.9} for i, w in enumerate(words)]}


@pytest.fixture
def env(tmp_path):
    lib = Library(tmp_path / "songs")
    lib.create({"id": ID, "title": "Sol", "channel": "Banda", "duration": 60, "language": "pt", "state": "pronta", "error": None, "art": "a",
                "lyrics": {"synced": "[00:10.00] oi gente", "plain": "oi gente", "name": "Sol"}})
    lib.write_timing(ID, {"source": "palavra", "offset": 0.0, "lines": [line("oi jente", 10, 12), line("vamos cantar", 14, 16), line("tchau", 20, 21)]})
    jobs = Dispatch(lib)
    app = create_app(lib, jobs, Queue(tmp_path / "q.json"), lan={"ip": "10.0.0.5", "port": 8420}, key=KEY)
    # o endereço do Tailscale não é o da casa: só /mcp responde por ele
    with TestClient(app, base_url="http://100.64.0.9:8420") as client:
        def call(name, **arguments):
            answer = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
                                 headers={"Authorization": f"Bearer {mcp_key(KEY)}", "Accept": "application/json, text/event-stream"})
            result = answer.json()["result"]
            return result.get("isError", False), result["content"][0]["text"]
        yield client, call, lib, jobs


def seen(call):
    return re.search(r"versão: (\w+)", call("ler_musica", id=ID)[1])[1]


def texts(lib):
    return [item["text"] for item in lib.read_timing(ID)["lines"]]


def test_only_its_own_key_opens_it_and_it_opens_nothing_else(env):
    client, *_ = env
    for given in ({}, {"Authorization": f"Bearer {KEY}"}, {"Authorization": "Bearer x"}):
        assert client.post("/mcp", json={}, headers=given).status_code == 401
    assert client.get("/api/songs", headers={"Host": "10.0.0.5", "Authorization": f"Bearer {mcp_key(KEY)}"}).status_code == 403


def test_reads_song_reference_and_list(env):
    _, call, *_ = env
    assert "abcdefghijk | Sol | Banda | 3 linhas" in call("listar_musicas", busca="sol")[1]
    assert call("listar_musicas", busca="zzz")[1] == "nenhuma música"
    text = call("ler_musica", id=ID)[1]
    assert "1 | 10.00-12.00 | - | oi jente" in text
    assert "<11.00>jente" in call("ler_musica", id=ID, palavras=True)[1]
    assert "10.00 | oi gente" in call("ler_apoio", id=ID)[1]


def test_fixing_text_keeps_the_rhythm_and_undo_brings_it_back(env):
    _, call, lib, _ = env
    bad, text = call("corrigir_linhas", id=ID, versao=seen(call), de=1, ate=1, linhas=["10.00-12.00 | 1+2 | oi gente"])
    first = lib.read_timing(ID)["lines"][0]
    assert not bad and first["text"] == "oi gente" and first["singers"] == [0, 1] and first["words"][1]["start"] == 11
    assert "1 | 10.00-12.00 | 1+2 | oi gente" in text
    assert not call("desfazer", id=ID)[0] and texts(lib)[0] == "oi jente"


def test_splits_inserts_and_deletes_lines(env):
    _, call, lib, _ = env
    call("corrigir_linhas", id=ID, versao=seen(call), de=2, ate=2, linhas=["14-15 | - | vamos", "15-16 | 2 | <15.0>cantar <15.8>já"])
    assert texts(lib) == ["oi jente", "vamos", "cantar já", "tchau"] and lib.read_timing(ID)["lines"][2]["words"][1]["start"] == 15.8
    call("corrigir_linhas", id=ID, versao=seen(call), de=5, ate=4, linhas=["30-32 | - | fim de festa"])
    call("corrigir_linhas", id=ID, versao=seen(call), de=1, ate=1, linhas=[])
    assert texts(lib) == ["vamos", "cantar já", "tchau", "fim de festa"]
    last = lib.read_timing(ID)["lines"][-1]
    assert (last["start"], last["end"], len(last["words"])) == (30, 32, 3)


def test_moves_times_and_sets_singers(env):
    _, call, lib, _ = env
    call("mover_tempos", id=ID, versao=seen(call), segundos=-1.5)
    lines = lib.read_timing(ID)["lines"]
    assert [item["start"] for item in lines] == [8.5, 12.5, 18.5] and lines[0]["words"][0]["start"] == 8.5
    call("definir_cantores", id=ID, versao=seen(call), de=2, ate=3, quem="3")
    assert [item["singers"] for item in lib.read_timing(ID)["lines"]] == [[], [2], [2]]


def test_the_general_shift_is_folded_into_the_times(env):
    _, call, lib, _ = env
    lib.write_timing(ID, lib.read_timing(ID) | {"offset": 2.0})
    assert "1 | 12.00-14.00" in call("ler_musica", id=ID)[1]
    call("definir_cantores", id=ID, versao=seen(call), de=1, ate=1, quem="1")
    saved = lib.read_timing(ID)
    assert saved["offset"] == 0 and saved["lines"][0]["start"] == 12


@pytest.mark.parametrize("row", ["oi", "12-10 | - | oi", "10-99 | - | oi", "10-12 | 4 | oi", "10-12 | - | <10>oi gente", "19-19.5 | - | fora de ordem"])
def test_a_bad_line_changes_nothing(env, row):
    _, call, lib, _ = env
    before = lib.read_timing(ID)
    assert call("corrigir_linhas", id=ID, versao=seen(call), de=1, ate=1, linhas=[row])[0]
    assert lib.read_timing(ID) == before


def test_refuses_old_reads_and_wrong_ids(env):
    _, call, lib, jobs = env
    old = seen(call)
    call("mover_tempos", id=ID, versao=old, segundos=1)
    assert "mudou" in call("mover_tempos", id=ID, versao=old, segundos=1)[1]
    assert all("não achei" in call("ler_musica", id=i)[1] for i in ("../../etc/x", "aaaaaaaaaaa"))
    jobs.reserve(ID)  # com o computador ouvindo a voz ainda dá para corrigir
    assert not call("mover_tempos", id=ID, versao=seen(call), segundos=1)[0] and not call("desfazer", id=ID)[0]


def test_swaps_only_the_wrong_words(env):
    _, call, lib, _ = env
    assert "não achei" in call("trocar_palavras", id=ID, versao=seen(call), errado="gente", certo="x")[1]
    assert "não achei" in call("trocar_palavras", id=ID, versao=seen(call), errado="jente", certo="gente", linha=2)[1]
    assert "não achei" in call("trocar_palavras", id=ID, versao=seen(call), errado="jent", certo="gent")[1]  # só palavra inteira
    assert not call("trocar_palavras", id=ID, versao=seen(call), errado="JENTE", certo="gente")[0]
    first = lib.read_timing(ID)["lines"][0]
    assert first["text"] == "oi gente" and first["words"][1] == {"text": " gente", "start": 11, "end": 12, "probability": 0.9}
    assert call("trocar_palavras", id=ID, versao=seen(call), errado="tchau", certo="")[0]  # não deixa linha vazia


def test_copies_from_the_reference_by_number(env):
    _, call, lib, _ = env
    assert not call("usar_referencia", id=ID, versao=seen(call), de=1, ate=1, ref_de=1)[0]
    assert texts(lib) == ["oi gente", "vamos cantar", "tchau"]
    assert "vai de 1 a 1" in call("usar_referencia", id=ID, versao=seen(call), de=1, ate=2, ref_de=1)[1]


def test_corrections_in_a_row_are_heard_once_and_marked_times_are_kept(env):
    _, call, lib, jobs = env
    call("corrigir_linhas", id=ID, versao=seen(call), de=1, ate=1, linhas=["10.00-12.00 | - | <10.0>oi <10.3>gente"])
    assert lib.read_timing(ID)["lines"][0]["ouvida"] and "ouvida" not in lib.read_timing(ID)["lines"][1]
    assert jobs.claim() is None  # espera a leva acabar
    now = jobs.clock()
    jobs.clock = lambda: now + 60
    assert jobs.claim()[0] == ID


def test_colours_become_hues_and_go_back_to_the_cover(env):
    _, call, lib, _ = env
    assert not call("mudar_cores", id=ID, cores=["#ff0000", "#00ff00", "#0000ff"])[0]
    assert lib.get(ID)["cores"] == [0, 120, 240]
    assert call("mudar_cores", id=ID, cores=["#ff0000", "#808080", "#0000ff"])[0] and call("mudar_cores", id=ID, cores=["red"])[0]
    call("mudar_cores", id=ID, cores=[])
    assert lib.get(ID)["cores"] is None


def test_the_guide_reaches_the_client(env):
    client, *_ = env
    hello = client.post("/mcp", headers={"Authorization": f"Bearer {mcp_key(KEY)}", "Accept": "application/json, text/event-stream"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
    assert "Como corrigir" in json.dumps(hello.json(), ensure_ascii=False)


def test_finds_a_reference_and_copies_a_stretch_with_another_number_of_lines(env, monkeypatch):
    _, call, lib, _ = env
    asked = []
    synced = "[00:09.00] oi gente boa\n[00:13.00] vamos cantar\n[00:15.00] todo mundo\n[00:19.00] tchau tchau"
    found = [{"synced": synced, "plain": "", "name": "Outra", "duration": 90}, {"synced": synced, "plain": "", "name": "Banda - Sol", "duration": 61}]
    monkeypatch.setattr("karaoke.lyrics.search_lyrics", lambda q: asked.append(q) or found)
    lib.write_timing(ID, {"source": "ouvida", "offset": 0.0, "lines": [
        line("oi jente boa", 10, 12, [1]), line("vamos cantar", 14, 18, [0]), line("tchau tchau", 20, 21)]})
    before = texts(lib)
    assert "Banda - Sol" in call("buscar_referencia", id=ID, busca="banda sol")[1] and asked == ["banda sol"] and texts(lib) == before
    assert "3 | 15.00 | todo mundo" in call("ler_apoio", id=ID)[1]
    assert not call("usar_referencia", id=ID, versao=seen(call), de=1, ate=2, ref_de=1, ref_ate=3)[0]
    lines = lib.read_timing(ID)["lines"]
    assert [x["text"] for x in lines] == ["oi gente boa", "vamos cantar", "todo mundo", "tchau tchau"]
    assert [x["start"] for x in lines] == [10, 14, 16, 20]  # a referência estava 1 s adiantada
    assert [x["singers"] for x in lines] == [[1], [0], [0], []]
    found.pop()
    assert "nenhuma" in call("buscar_referencia", id=ID)[1]
