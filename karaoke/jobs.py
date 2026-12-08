import json
import queue
import shutil
import subprocess
import sys
import threading

from karaoke import lyrics, youtube
from karaoke.timing import choose

DONE = ("pronta", "sem_letra", "erro")


class Jobs:
    """Fila com um trabalho por vez: a GPU de 6 GB não aguenta dois."""

    def __init__(self, library, run=subprocess.run):
        self.library = library
        self.run = run
        self._queue = queue.Queue()
        self._pending = set()  # na fila ou rodando
        self._lock = threading.Lock()

    def add(self, id: str):
        with self._lock:  # duplo clique não vira dois trabalhos
            if id in self._pending:
                return
            self._pending.add(id)
        self.library.update(id, state="fila", error=None)
        self._queue.put(id)

    def busy(self, id: str) -> bool:
        return id in self._pending

    def start(self):
        for meta in self.library.list():
            if meta["state"] not in DONE:
                self.add(meta["id"])
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            id = self._queue.get()
            try:
                self.process(id)
            finally:
                with self._lock:
                    self._pending.discard(id)

    def _gpu(self, step: str, *args):
        self.run([sys.executable, "-m", f"karaoke.gpu.{step}", *map(str, args)],
                 check=True, capture_output=True, text=True)

    def process(self, id: str):
        lib = self.library
        try:
            meta, song = lib.get(id), lib.dir(id)
            if not any(song.glob("source.*")):
                lib.update(id, state="baixando")
                self._download(id, song)
            if not all((song / f"{n}.flac").exists() for n in ("instrumental", "lead", "backing")):
                lib.update(id, state="separando")
                self._gpu("separate", song)

            query = lyrics.search_query(meta["title"], meta.get("channel", ""))
            if not meta.get("art"):
                try:
                    lib.update(id, art=lyrics.find_art(query))
                except Exception:
                    pass  # capa é enfeite

            found = meta.get("lyrics")
            if not found:
                try:
                    found = lyrics.pick(lyrics.search_lyrics(query), meta["duration"])
                except Exception:
                    found = None  # site fora do ar: o usuário escolhe depois
                if not found:
                    lib.update(id, state="sem_letra")
                    return
                lib.update(id, lyrics={k: found[k] for k in ("synced", "plain", "name")})

            lib.update(id, state="alinhando")
            self._align(id, found, meta["language"])
            lib.update(id, state="pronta", error=None)
        except Exception as e:
            detail = (getattr(e, "stderr", None) or str(e)).strip().splitlines()
            lib.update(id, state="erro", error=(detail[-1] if detail else type(e).__name__)[:300])

    def _download(self, id: str, song):
        partial = song / "download"  # só sai daqui quando está inteiro
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir()
        youtube.download(id, partial)
        for path in partial.glob("source.*"):
            path.replace(song / path.name)
        shutil.rmtree(partial)

    def _align(self, id: str, found: dict, language: str):
        song = self.library.dir(id)
        lrc = lyrics.parse_lrc(found["synced"]) if found.get("synced") else None
        texts = [l["text"] for l in lrc] if lrc else [t.strip() for t in found["plain"].splitlines() if t.strip()]
        if not texts:
            raise ValueError("letra vazia")
        (song / "lines.txt").write_text("\n".join(texts))
        self._gpu("align", song, language)
        result = json.loads((song / "align.json").read_text())
        self.library.write_timing(id, choose(result["lines"], lrc, texts, result["voiced"]))
