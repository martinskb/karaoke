import os
import subprocess
import time

import pytest
from test_tv import ID, META, env, phone  # noqa: F401

from karaoke import palco, tom
from karaoke.library import Library
from karaoke.queue import Queue


def test_a_ready_song_waits_its_turn_and_only_the_owner_or_the_tv_takes_it_out(env):
    host, tv, client, lib, _ = env
    ana = phone(host, client, "sala")
    item = ana.post("/api/vez", json={"song_id": ID, "name": "Ana"}).json()["item"]
    got = tv.get("/api/vez?tela=sala").json()
    assert [(t["name"], t["title"], t["item"]) for t in got] == [("Ana", "T", item)]
    assert tv.get("/api/vez?tela=quarto").json() == []
    assert ana.get("/api/queue").json() == []  # a vez não é a lista de downloads
    assert tv.delete(f"/api/vez/{item}?tela=quarto").status_code == 404
    assert tv.delete(f"/api/vez/{item}?tela=sala").status_code == 200
    lib.update(ID, state="baixando")
    assert ana.post("/api/vez", json={"song_id": ID, "name": "Ana"}).status_code == 409


def test_yesterdays_turn_is_gone(tmp_path, monkeypatch):
    turns = Queue(tmp_path / "vez.json", hours=12)
    turns.add(ID, "Ana", "a")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 13 * 3600)
    assert turns.view("a") == []


def test_the_phone_controls_only_the_screen_it_joined_and_only_while_it_plays(env):
    host, tv, client, lib, _ = env
    ana = phone(host, client, "sala")
    assert ana.post("/api/palco", json={"acao": "pausa"}).status_code == 409
    start = tv.get("/api/palco?tela=sala").json()["n"]
    tv.post("/api/palco/agora?tela=sala", json={"song_id": ID, "nome": "Ana"})
    assert ana.get("/api/status").json()["agora"]["title"] == "T"
    assert lib.usage(ID)["vezes"] == 1
    tv.post("/api/palco/agora?tela=sala", json={"song_id": ID, "pausado": True})
    assert lib.usage(ID)["vezes"] == 1  # pausar não conta outra vez
    for _ in range(2):
        assert ana.post("/api/palco", json={"acao": "tom", "valor": 2}).status_code == 200
    got = tv.get(f"/api/palco?tela=sala&n={start}").json()
    assert [t["acao"] for t in got["toques"]] == ["tom", "tom"] and got["n"] == start + 2
    # tela que acabou de abrir não repete toque antigo
    assert tv.get("/api/palco?tela=sala").json()["toques"] == []
    tv.post("/api/palco/agora?tela=sala", json={"song_id": None})
    assert ana.get("/api/status").json()["agora"] is None
    # quem ouve os toques e diz o que toca é a tela
    assert ana.get("/api/palco?n=0").status_code == 403
    assert ana.post("/api/palco/agora", json={}).status_code == 403


def test_a_tv_that_went_dark_is_not_playing():
    now = [0.0]
    stage = palco.Stage(clock=lambda: now[0])
    stage.now = {"title": "T"}
    assert stage.playing() is None
    stage.after(0)
    assert stage.playing()
    now[0] = 60
    assert stage.playing() is None


def timing(text):
    return {"source": "ouvida", "offset": 0.0, "lines": [{"text": text, "start": 1.0, "end": 2.0, "words": []}]}


def text_of(lib):
    return lib.read_timing(ID)["lines"][0]["text"]


def test_lyrics_go_back_and_the_first_version_is_never_lost(tmp_path, monkeypatch):
    lib = Library(tmp_path)
    lib.create(META)
    now = [1000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    lib.write_timing(ID, timing("original"))
    assert lib.previous_timing(ID) is None
    for n in range(30):
        now[0] += 500
        lib.write_timing(ID, timing(f"v{n}"))
    lib.write_timing(ID, timing("v29 de novo"))  # logo em seguida: a mesma versão
    lib.previous_timing(ID)
    assert text_of(lib) == "v28"
    while lib.previous_timing(ID):
        pass
    assert text_of(lib) == "original"


def test_failed_new_lyrics_bring_the_old_timing_back(tmp_path):
    lib = Library(tmp_path)
    lib.create(META)
    lib.write_timing(ID, timing("boa"))
    lib.drop_timing(ID)
    lib.update(ID, state="erro", error="x")
    assert lib.recover(ID) and lib.get(ID)["state"] == "pronta" and text_of(lib) == "boa"
    assert not lib.recover(ID)


def test_guest_can_undo_and_the_list_is_light(env):
    host, tv, client, lib, _ = env
    lib.update(ID, lyrics={"plain": "letra enorme"})
    lib.write_timing(ID, timing("um"))
    lib.write_timing(ID, timing("dois"))
    ana = phone(host, client, "sala")
    assert ana.post(f"/api/songs/{ID}/timing/voltar").status_code == 200 and text_of(lib) == "um"
    assert ana.post(f"/api/songs/{ID}/timing/voltar").status_code == 409
    assert "letra enorme" not in host.get("/api/songs").text
    assert tv.put(f"/api/songs/{ID}/favorita", json={"favorita": True}).status_code == 200
    assert host.get("/api/songs").json()[0]["favorita"] is True
    assert ana.put(f"/api/songs/{ID}/favorita", json={"favorita": True}).status_code == 403


def test_scores_keep_the_best_of_each_person(env):
    host, tv, client, _, _ = env
    for name, score in (("Ana", 70), ("ana", 60), ("Leo", 90), ("Ana", 80)):
        got = host.post(f"/api/songs/{ID}/notas", json={"nome": name, "nota": score}).json()
    assert got == [{"nome": "Leo", "nota": 90}, {"nome": "Ana", "nota": 80}]
    assert phone(host, client, "sala").get(f"/api/songs/{ID}/notas").status_code == 403


def test_tone_changes_the_pitch_and_speed_changes_the_length(env):
    host, tv, client, lib, _ = env
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:duration=4", lib.dir(ID) / "tv.m4a"], check=True)

    def probe(tone, speed):
        import numpy as np
        path = tom.render(lib.dir(ID) / "tv.m4a", lib.root.parent / "tons", tone, speed)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout
        wave = np.frombuffer(raw, "f4")
        middle = wave[44100:88200]
        return len(wave) / 44100, float(np.argmax(np.abs(np.fft.rfft(middle * np.hanning(44100)))))

    length, hertz = probe(2, 100)
    assert length == pytest.approx(4, abs=0.1) and hertz == pytest.approx(494, abs=4)
    length, hertz = probe(0, 80)
    assert length == pytest.approx(5, abs=0.1) and hertz == pytest.approx(440, abs=4)
    got = tv.get(f"/api/songs/{ID}/audio/tv?tom=-2")
    assert got.status_code == 200 and got.headers["content-type"] == "audio/flac"
    assert tv.get(f"/api/songs/{ID}/audio/tv?tom=9").status_code == 422


def test_updating_a_song_keeps_its_place_in_the_list(tmp_path):
    library = Library(tmp_path)
    ids = ["a" * 11, "b" * 11]
    for i, id in enumerate(ids):
        library.create({"id": id, "title": id, "state": "pronta"})
        os.utime(library.dir(id) / "meta.json", (1000 + i, 1000 + i))
    library.update(ids[0], title="outro nome")
    assert [m["id"] for m in library.list()] == ids


def test_the_phone_gets_the_song_position_moving_with_the_clock():
    now = [100.0]
    stage = palco.Stage(clock=lambda: now[0])
    stage.after(0)
    stage.told = now[0]
    stage.now = {"pos": 10.0, "pausado": False, "velocidade": 80}
    now[0] += 5
    assert stage.playing()["pos"] == 14.0
    stage.now["pausado"] = True
    assert stage.playing()["pos"] == 10.0
