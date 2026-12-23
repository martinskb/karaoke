import json
import subprocess

import httpx
import pytest

from karaoke import jobs as jobs_mod
from karaoke.jobs import Jobs
from karaoke.library import Library

ID = "abcdefghijk"
LYRICS = {"synced": "[00:01.00]um\n[00:03.00]dois", "plain": "um\ndois", "name": "x", "duration": 100}


@pytest.fixture
def env(tmp_path, monkeypatch):
    lib = Library(tmp_path)
    lib.create({"id": ID, "title": "T", "duration": 100, "language": "pt", "state": "fila",
                "error": None, "lyrics": None, "art": None})
    monkeypatch.setattr(jobs_mod.youtube, "download", lambda id, d: (d / "source.webm").write_text("x"))
    monkeypatch.setattr(jobs_mod.lyrics, "search_lyrics", lambda q: [LYRICS])
    monkeypatch.setattr(jobs_mod.lyrics, "find_art", lambda q: "art-url")
    calls = []

    def run(cmd, **kwargs):
        step, song = cmd[2].rsplit(".", 1)[1], lib.dir(ID)
        calls.append(step)
        if step == "separate":
            for name in ("instrumental", "lead", "backing"):
                (song / f"{name}.flac").write_text("x")
        elif step == "pitch":
            (song / "melody.json").write_text("{}")
        else:
            (song / "align.json").write_text(json.dumps({"lines": None, "voiced": []}))

    return lib, Jobs(lib, run=run), calls, monkeypatch


def raiser(error):
    def f(*args, **kwargs):
        raise error
    return f


def test_full_run(env):
    lib, jobs, calls, _ = env
    jobs.process(ID)
    meta = lib.get(ID)
    assert (meta["state"], meta["art"], calls) == ("pronta", "art-url", ["separate", "pitch", "align"])
    assert lib.read_timing(ID)["source"] == "linha"


def test_nothing_heard_and_no_lyrics_leaves_sem_letra(env):
    lib, jobs, _, mp = env
    mp.setattr(jobs_mod.lyrics, "search_lyrics", raiser(httpx.ConnectError("off")))
    jobs.process(ID)
    assert lib.get(ID)["state"] == "sem_letra"


def test_art_failure_is_not_fatal(env):
    lib, jobs, _, mp = env
    mp.setattr(jobs_mod.lyrics, "find_art", raiser(httpx.ConnectError("off")))
    mp.setattr(jobs_mod.lyrics.httpx, "head", raiser(httpx.ConnectError("off")))
    jobs.process(ID)
    assert (lib.get(ID)["state"], lib.get(ID)["art"]) == ("pronta", f"https://i.ytimg.com/vi/{ID}/mqdefault.jpg")


def test_gpu_failure_sets_erro(env):
    lib, jobs, _, _ = env
    jobs.run = raiser(subprocess.CalledProcessError(1, "x", stderr="Traceback\nCUDA out of memory\n"))
    jobs.process(ID)
    assert lib.get(ID)["state"] == "erro"
    assert "CUDA out of memory" in lib.get(ID)["error"]


def test_start_requeues_interrupted(env):
    lib, jobs, _, mp = env
    lib.create(dict(lib.get(ID), id="b" * 11, state="pronta"))
    for name in ("melody.json", "voz.m4a"):  # completa: não volta para a fila
        (lib.dir("b" * 11) / name).write_text("{}")
    lib.update(ID, state="separando")
    mp.setattr(jobs_mod.threading.Thread, "start", lambda self: None)
    jobs.start()
    assert jobs.busy(ID) and not jobs.busy("b" * 11)


def test_partial_separation_runs_again(env):
    lib, jobs, calls, _ = env
    (lib.dir(ID) / "instrumental.flac").write_text("x")
    jobs.process(ID)
    assert "separate" in calls


def test_adding_twice_queues_once(env):
    _, jobs, _, _ = env
    jobs.add(ID)
    jobs.add(ID)
    assert jobs._queue.qsize() == 1


def test_interrupted_download_is_downloaded_again(env):
    lib, jobs, _, mp = env

    def dies(id, dest):
        (dest / "source.webm.ytdl").write_text("meio")
        raise OSError("rede caiu")

    mp.setattr(jobs_mod.youtube, "download", dies)
    jobs.process(ID)
    mp.setattr(jobs_mod.youtube, "download", lambda id, d: (d / "source.webm").write_text("x"))
    jobs.process(ID)
    assert lib.get(ID)["state"] == "pronta"
    assert (lib.dir(ID) / "source.webm").exists()


def test_keeps_the_candidate_that_fit_the_voice(env):
    lib, jobs, _, mp = env
    other = LYRICS | {"name": "certa", "synced": "[00:02.00]um\n[00:04.00]dois"}
    mp.setattr(jobs_mod.lyrics, "search_lyrics", lambda q: [LYRICS, other])
    inner = jobs.run

    def run(cmd, **kwargs):
        inner(cmd, **kwargs)
        if cmd[2].endswith("align"):
            assert len(json.loads((lib.dir(ID) / "candidates.json").read_text())) == 2
            (lib.dir(ID) / "align.json").write_text(json.dumps({"lines": None, "voiced": [], "choice": 1, "shift": 5.0}))

    jobs.run = run
    jobs.process(ID)
    assert lib.get(ID)["lyrics"]["name"] == "certa"
    assert lib.read_timing(ID)["lines"][0]["start"] == 7.0


def test_backfill_keeps_adjusted_timing(env):
    lib, jobs, calls, mp = env
    for name in ("instrumental.flac", "lead.flac", "backing.flac", "source.webm"):
        (lib.dir(ID) / name).write_text("x")
    lib.update(ID, state="pronta", lyrics=LYRICS)
    lib.write_timing(ID, {"source": "palavra", "offset": 2.5, "lines": []})
    mp.setattr(jobs_mod.threading.Thread, "start", lambda self: None)
    jobs.start()
    assert jobs.busy(ID)
    jobs.process(ID)
    assert calls == ["pitch"]
    assert lib.read_timing(ID)["offset"] == 2.5
    assert lib.get(ID)["state"] == "pronta"


def old_ready_song(lib):
    for name in ("instrumental.flac", "lead.flac", "backing.flac", "source.webm"):
        (lib.dir(ID) / name).write_text("x")
    lib.update(ID, state="pronta", lyrics=LYRICS)
    lib.write_timing(ID, {"source": "palavra", "offset": 2.5, "lines": []})


def test_backfill_never_takes_the_song_offline(env):
    lib, jobs, _, _ = env
    old_ready_song(lib)
    seen = []
    jobs.run = lambda cmd, **kw: seen.append(lib.get(ID)["state"])
    jobs.add(ID)
    seen.append(lib.get(ID)["state"])
    jobs.process(ID)
    assert set(seen) == {"pronta"}


@pytest.mark.parametrize("old", [True, False])
def test_melody_failure_still_leaves_the_song_singable(env, old):
    lib, jobs, _, _ = env
    if old:
        old_ready_song(lib)
    inner = jobs.run

    def run(cmd, **kwargs):
        if cmd[2].endswith("pitch"):
            raise subprocess.CalledProcessError(1, cmd, stderr="CUDA out of memory")
        inner(cmd, **kwargs)

    jobs.run = run
    jobs.process(ID)
    assert lib.get(ID)["state"] == "pronta"


def test_japanese_aligns_on_japanese_and_shows_the_ready_romaji(env):
    lib, jobs, _, mp = env
    lib.update(ID, language="ja")
    japanese = {"synced": "[00:01.00]君の名前", "plain": "君の名前", "name": "ja", "duration": 100}
    ready = {"synced": "[00:01.00]Kimi no namae", "plain": "Kimi no namae", "name": "rom", "duration": 100}
    mp.setattr(jobs_mod.lyrics, "search_lyrics", lambda q: [ready, japanese])
    aligned = []

    def run(cmd, **kwargs):
        song = lib.dir(ID)
        if cmd[2].endswith("align"):
            aligned.extend(json.loads((song / "candidates.json").read_text()))
            words = [{"text": c, "start": 1.0 + i, "end": 2.0 + i, "probability": 0.9} for i, c in enumerate("君の名前")]
            (song / "align.json").write_text(json.dumps(
                {"lines": [{"text": "君の名前", "start": 1.0, "end": 5.0, "words": words}], "voiced": [], "choice": 0}))
        elif cmd[2].endswith("separate"):
            for name in ("instrumental", "lead", "backing"):
                (song / f"{name}.flac").write_text("x")

    jobs.run = run
    jobs.process(ID)
    assert lib.get(ID)["state"] == "pronta", lib.get(ID)["error"]
    assert [c[0]["text"] for c in aligned] == ["君の名前"]
    timing = lib.read_timing(ID)
    assert (timing["source"], timing["lines"][0]["text"]) == ("palavra", "Kimi no namae")


def hear(lib, jobs, sentence):
    """GPU de mentira que "ouve" uma palavra por segundo."""
    words = [{"text": " " + w, "start": 10.0 + i, "end": 11.0 + i, "probability": 0.9}
             for i, w in enumerate(sentence.split())]
    heard = [{"text": sentence, "start": 10.0, "end": words[-1]["end"], "words": words}]

    def run(cmd, **kwargs):
        song = lib.dir(ID)
        if cmd[2].endswith("align"):
            (song / "align.json").write_text(json.dumps({"lines": heard, "voiced": [[9.0, 30.0]]}))
        elif cmd[2].endswith("separate"):
            for name in ("instrumental", "lead", "backing"):
                (song / f"{name}.flac").write_text("x")

    jobs.run = run


def test_without_lyrics_anywhere_the_app_writes_what_it_hears(env):
    lib, jobs, _, mp = env
    mp.setattr(jobs_mod.lyrics, "search_lyrics", lambda q: [])
    hear(lib, jobs, "deixa a fera girar")
    jobs.process(ID)
    timing = lib.read_timing(ID)
    assert lib.get(ID)["state"] == "pronta", lib.get(ID)["error"]
    assert (timing["source"], timing["lines"][0]["text"]) == ("ouvida", "deixa a fera girar")


def test_pasted_text_is_shown_with_the_heard_times(env):
    lib, jobs, _, _ = env
    lib.update(ID, lyrics={"synced": None, "plain": "Deixa a fera\nGirar!", "name": "colada"})
    hear(lib, jobs, "deixa a feira girar")  # uma palavra ouvida errado
    jobs.process(ID)
    timing = lib.read_timing(ID)
    assert timing["source"] == "palavra", lib.get(ID)["error"]
    assert [(l["text"], l["start"]) for l in timing["lines"]] == [("Deixa a fera", 10.0), ("Girar!", 13.0)]


def test_a_stuck_step_fails_the_song_with_a_clear_reason(env):
    lib, jobs, _, _ = env
    jobs.run = raiser(subprocess.TimeoutExpired("x", 900, stderr=b"lixo"))
    jobs.process(ID)
    assert lib.get(ID)["state"] == "erro" and "15 minutos" in lib.get(ID)["error"]
