import json
import time

import pytest
from fastapi.testclient import TestClient

from karaoke import jobs as jobs_mod
from karaoke import migrate, worker
from karaoke.app import create_app
from karaoke.bridge import Dispatch
from karaoke.jobs import Jobs
from karaoke.library import Library
from karaoke.queue import Queue
from karaoke.timing import heard_key

ID = "abcdefghijk"
LYRICS = {"synced": "[00:01.00]um", "plain": "um", "name": "x", "duration": 100}
META = {"id": ID, "title": "T", "channel": "C", "duration": 100, "language": "pt", "state": "fila",
        "error": None, "lyrics": None, "art": None}


@pytest.fixture
def env(tmp_path, monkeypatch):
    remote, local = Library(tmp_path / "ponte" / "songs"), Library(tmp_path / "pc" / "songs")
    remote.create(META)
    dispatch = Dispatch(remote)
    app = create_app(remote, dispatch, Queue(tmp_path / "q.json"), key="k")
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"Authorization": "Bearer k"})
    monkeypatch.setattr(jobs_mod.youtube, "download", lambda id, d: (d / "source.webm").write_text("x"))
    monkeypatch.setattr(jobs_mod.lyrics, "search_lyrics", lambda q: [LYRICS])
    monkeypatch.setattr(jobs_mod.lyrics, "find_art", lambda q: "art-url")

    def run(cmd, **kwargs):
        step, song = cmd[2].rsplit(".", 1)[1], local.dir(ID)
        if step == "separate":
            for name in ("instrumental", "lead", "backing"):
                (song / f"{name}.flac").write_text(name)
        elif step == "pitch":
            (song / "melody.json").write_text("{}")
        else:
            (song / "align.json").write_text(json.dumps({"lines": None, "voiced": []}))

    dispatch.add(ID)
    return client, remote, local, dispatch, Jobs(local, run=run), monkeypatch


def test_computer_prepares_and_sends_everything(env):
    client, remote, local, _, jobs, _ = env
    assert worker.work_once(client, local, jobs) is True
    meta = remote.get(ID)
    assert (meta["state"], meta["art"], meta["lyrics"]["name"]) == ("pronta", "art-url", "x")
    assert sorted(p.name for p in remote.dir(ID).iterdir()) == [
        "backing.flac", "instrumental.flac", "lead.flac", "melody.json", "meta.json", "timing.json"]
    # a música já toca; a volta seguinte é só para ouvir a voz (o "run" de mentira não ouve nada) e não se repete
    assert worker.work_once(client, local, jobs) is True
    assert worker.work_once(client, local, jobs) is False


def test_edit_is_heard_without_losing_what_changed_meanwhile(env):
    client, remote, local, dispatch, jobs, _ = env
    def line(text, start):
        return {"text": text, "start": start, "end": start + 2, "singers": [1],
                "words": [{"text": text, "start": start, "end": start + 2, "probability": 1}]}
    url = f"/api/songs/{ID}/timing"
    worker.work_once(client, local, jobs)
    worker.work_once(client, local, jobs)
    body = {"source": "palavra", "offset": 0, "lines": [line("sol", 1), line("mar", 5)]}
    assert client.put(url, json=body).json() == {"ouvindo": True}
    rounds = []

    def run(cmd, **kwargs):
        lines = json.loads((local.dir(ID) / "timing.json").read_text())["lines"]
        new = [x for x in lines if x.get("ouvida") != heard_key(x)]
        rounds.append([x["text"] for x in new])
        (local.dir(ID) / "ouvido.json").write_text(json.dumps({
            heard_key(x): [{"start": x["start"] + 0.2, "end": x["end"], "probability": 0.8, "fill": [0.7, 0.9]}] for x in new}))
        if len(rounds) == 1:  # alguém corrige a segunda frase enquanto a voz é ouvida
            client.put(url, json=body | {"lines": [line("sol", 1), line("lua", 5)]}, headers={"X-Reserva": ""})

    jobs.run = run
    assert worker.work_once(client, local, jobs) is True
    first, second = remote.read_timing(ID)["lines"]
    assert first["words"][0] == {"text": "sol", "start": 1.2, "end": 3, "probability": 0.8, "fill": [0.7, 0.9]} and first["singers"] == [1]
    assert second["text"] == "lua" and "ouvida" not in second
    assert worker.work_once(client, local, jobs) is True
    assert rounds == [["sol", "mar"], ["lua"]] and remote.read_timing(ID)["lines"][1]["words"][0]["start"] == 5.2
    assert worker.work_once(client, local, jobs) is False and client.get(url + "/ouvindo").json() == {"ouvindo": False}
    # salvar sem mudar nada não chama o computador; desfazer não ouve de novo
    assert client.put(url, json=remote.read_timing(ID)).json() == {"ouvindo": False}


def test_computer_keeps_signalling_while_it_listens_to_a_ready_song(env):
    client, remote, local, dispatch, jobs, mp = env
    worker.work_once(client, local, jobs)
    mp.setattr(worker, "BEAT", 0.02)
    now = dispatch.clock()
    ages = []

    def run(cmd, **kwargs):
        dispatch.clock = lambda: now + 80  # passou mais que os 30 s que valem como "ligado"
        time.sleep(0.2)
        ages.append((dispatch.listening(ID), dispatch.busy(ID), remote.get(ID)["state"]))
        (local.dir(ID) / "ouvido.json").write_text("{}")

    jobs.run = run
    assert worker.work_once(client, local, jobs) is True
    assert ages[0] == (True, True, "pronta")


def test_interrupted_upload_resumes_without_resending(env):
    client, remote, local, dispatch, jobs, mp = env
    sent, real = [], client.put

    def flaky(url, **kwargs):
        if len(sent) == 2:
            raise ConnectionError("caiu")
        sent.append(url.rsplit("/", 1)[1])
        return real(url, **kwargs)

    mp.setattr(client, "put", flaky)
    with pytest.raises(ConnectionError):
        worker.work_once(client, local, jobs)
    assert remote.get(ID)["state"] != "pronta"
    # como se o prazo tivesse vencido
    dispatch._jobs[ID]["until"] = 0
    again = []
    mp.setattr(client, "put", lambda url, **kw: again.append(url.rsplit("/", 1)[1]) or real(url, **kw))
    worker.work_once(client, local, jobs)
    assert not set(sent) & set(again) and remote.get(ID)["state"] == "pronta"


def test_new_lyrics_are_realigned_without_downloading_again(env):
    client, remote, local, dispatch, jobs, mp = env
    worker.work_once(client, local, jobs)
    for source in local.dir(ID).glob("source.*"):
        source.unlink()
    mp.setattr(jobs_mod.youtube, "download", lambda *a: pytest.fail("baixou de novo"))
    client.put(f"/api/songs/{ID}/lyrics", json={"synced": "[00:02.00]dois", "plain": "dois", "name": "y", "language": "pt"})
    worker.work_once(client, local, jobs)
    assert remote.read_timing(ID)["lines"][0]["text"] == "dois"


def test_processing_error_reaches_the_bridge(env):
    client, remote, local, _, jobs, _ = env

    def boom(*a, **k):
        raise RuntimeError("CUDA out of memory")

    jobs.run = boom
    worker.work_once(client, local, jobs)
    assert remote.get(ID)["state"] == "erro" and "CUDA" in remote.get(ID)["error"]


def test_truncated_local_copy_is_replaced_not_sent_back(env):
    client, remote, local, _, jobs, _ = env
    worker.work_once(client, local, jobs)
    (local.dir(ID) / "lead.flac").write_text("cort")  # download interrompido
    client.put(f"/api/songs/{ID}/lyrics", json={"synced": "[00:02.00]dois", "plain": "dois", "name": "y", "language": "pt"})
    worker.work_once(client, local, jobs)
    assert (remote.dir(ID) / "lead.flac").read_text() == "lead"
    assert (local.dir(ID) / "lead.flac").read_text() == "lead"


def test_songs_made_before_the_bridge_are_copied_over_once(env):
    client, remote, local, _, _, _ = env
    old = "zzzzzzzzzzz"
    local.create(META | {"id": old, "state": "pronta", "art": "capa", "lyrics": LYRICS})
    for name in ("instrumental.flac", "lead.flac", "backing.flac", "melody.json"):
        (local.dir(old) / name).write_text(name)
    local.write_timing(old, {"lines": [], "offset": 1.5})
    local.create(META | {"id": "yyyyyyyyyyy", "state": "separando"})  # incompleta: fica
    assert migrate.send(client, local) == (1, 0, [])
    assert remote.get(old)["state"] == "pronta" and remote.get(old)["art"] == "capa"
    assert remote.read_timing(old)["offset"] == 1.5
    assert (remote.dir(old) / "lead.flac").read_text() == "lead.flac"
    assert remote.get("yyyyyyyyyyy") is None
    assert migrate.send(client, local) == (0, 1, [])


def test_one_bad_song_does_not_stop_the_others(env):
    client, remote, local, dispatch, _, _ = env
    local.create(META | {"id": "wwwwwwwwwww", "title": "longa demais", "state": "pronta", "duration": 2000})
    local.create(META | {"id": "vvvvvvvvvvv", "title": "ocupada", "state": "pronta"})
    local.create(META | {"id": "zzzzzzzzzzz", "state": "sem_letra"})
    remote.create(META | {"id": "vvvvvvvvvvv", "title": "ocupada"})
    dispatch.reserve("vvvvvvvvvvv")
    copied, kept, left = migrate.send(client, local)
    assert (copied, kept) == (1, 0)
    assert [title for title, _ in left] == ["longa demais", "ocupada"]
