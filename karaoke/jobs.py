import json
import logging
import queue
import shutil
import subprocess
import sys
import threading

from karaoke import compact, lyrics, romaji, youtube
from karaoke.timing import choose, shifted, spread, sung, tidy, unheard, with_speech

DONE = ("pronta", "sem_letra", "erro")
LIMIT = 900  # s por etapa: uma música travada não segura as outras
log = logging.getLogger(__name__)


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
        if not self._ready(id):  # atualizar só a melodia não tira a música do ar
            self.library.update(id, state="fila", error=None)
        self._queue.put(id)

    def _ready(self, id: str) -> bool:
        return self.library.get(id)["state"] == "pronta" and self.library.read_timing(id) is not None

    def pending(self) -> int:
        return len(self._pending)

    def busy(self, id: str) -> bool:
        return id in self._pending

    def listen(self, id: str, wait: float = 0):
        if self._ready(id) and unheard(self.library.read_timing(id)):
            self.add(id)

    def listening(self, id: str) -> bool:
        return self.busy(id) and self._ready(id)

    def start(self):
        for meta in self.library.list():
            # música pronta de antes: refaz só o que falta (melodia da pontuação, áudio da TV)
            old = meta["state"] == "pronta" and not all(
                (self.library.dir(meta["id"]) / name).exists() for name in ("melody.json", "voz.m4a"))
            if meta["state"] not in DONE or old:
                self.add(meta["id"])
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            id = self._queue.get()
            try:
                self.process(id)
                self.library.recover(id)
                if self._ready(id):  # a música nova já toca enquanto as palavras são afinadas
                    self.refine(id)
            finally:
                with self._lock:
                    self._pending.discard(id)

    def _gpu(self, step: str, *args):
        try:
            self.run([sys.executable, "-m", f"karaoke.gpu.{step}", *map(str, args)],
                     check=True, capture_output=True, text=True, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"demorou mais de {LIMIT // 60} minutos; tente de novo com o computador na tomada e mais frio") from None

    def process(self, id: str):
        lib = self.library
        try:
            meta, song = lib.get(id), lib.dir(id)
            ready = self._ready(id)
            (song / "ouvido.json").unlink(missing_ok=True)

            def step(state):
                if not ready:
                    lib.update(id, state=state)

            separated = all((song / f"{n}.flac").exists() for n in ("instrumental", "lead", "backing"))
            if not separated and not any(song.glob("source.*")):
                step("baixando")
                self._download(id, song)
            if not separated:
                step("separando")
                self._gpu("separate", song)
            if not (song / "melody.json").exists():
                step("analisando")
                try:
                    self._gpu("pitch", song)
                except Exception as e:  # sem melodia só não há pontuação
                    log.warning("melodia de %s falhou: %s", id, getattr(e, "stderr", None) or e)

            try:
                compact.make(song)
            except Exception as e:  # sem o áudio leve só a TV não toca
                log.warning("áudio da TV de %s falhou: %s", id, getattr(e, "stderr", None) or e)

            query = lyrics.search_query(meta["title"], meta.get("channel", ""))
            if not meta.get("art"):
                try:
                    art = lyrics.find_art(query)
                except Exception:
                    art = None  # capa é enfeite
                lib.update(id, art=art or lyrics.video_art(id))

            # sincronia já feita (e talvez ajustada à mão) não é refeita
            if not lib.read_timing(id):
                options = [meta["lyrics"]] if meta.get("lyrics") else []
                found, japanese = [], meta["language"] == "ja"
                if not options or japanese:
                    try:
                        found = lyrics.search_lyrics(query)
                    except Exception:
                        pass  # site fora do ar: o usuário escolhe depois
                    options = options or lyrics.close_matches(found, meta["duration"])
                romaji_lines = None  # "ready" é da função step
                if japanese:
                    options, romaji_lines = self._japanese(options, found, meta["duration"])
                step("alinhando")
                if not options:  # nenhum banco tem: escreve o que ouvir
                    if not self._listen(id, meta["language"]):
                        lib.update(id, state="sem_letra")
                        return
                else:
                    found = self._align(id, options, meta["language"], romaji_lines)
                    lib.update(id, lyrics={k: found[k] for k in ("synced", "plain", "name")})
            lib.update(id, state="pronta", error=None)
            if ready:
                self.refine(id)
        except Exception as e:
            detail = (getattr(e, "stderr", None) or str(e)).strip().splitlines()
            lib.update(id, state="erro", error=(detail[-1] if detail else type(e).__name__)[:300])

    def refine(self, id: str):
        """Ouve a voz e acerta o tempo de cada palavra das frases novas ou editadas."""
        song = self.library.dir(id)
        for _ in range(3):  # de novo só se alguém editou enquanto ouvia
            if not (song / "lead.flac").exists() or not unheard(self.library.read_timing(id)):
                return
            try:
                self._gpu("listen", song, self.library.get(id)["language"])
                self.library.hear(id, json.loads((song / "ouvido.json").read_text()))
            except Exception as e:  # a letra continua com os tempos que tinha
                log.warning("ouvir %s falhou: %s", id, getattr(e, "stderr", None) or e)
                return

    def _download(self, id: str, song):
        partial = song / "download"  # só sai daqui quando está inteiro
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir()
        youtube.download(id, partial)
        for path in partial.glob("source.*"):
            path.replace(song / path.name)
        shutil.rmtree(partial)

    def _hear(self, id: str, language: str):
        """Roda o alinhador com o que houver na pasta (sem nada, ele transcreve)."""
        song = self.library.dir(id)
        self._gpu("align", song, language)
        return json.loads((song / "align.json").read_text())

    def _listen(self, id: str, language: str) -> bool:
        song = self.library.dir(id)
        (song / "candidates.json").unlink(missing_ok=True)
        (song / "lines.txt").unlink(missing_ok=True)
        result = self._hear(id, language)
        if result.get("language", language) != language:
            language = result["language"]
            self.library.update(id, language=language)
        heard = sung(result["lines"] or [], result["voiced"])
        if not heard:
            return False
        timing = {"source": "ouvida", "offset": 0.0, "lines": tidy(heard, result["voiced"])}
        self.library.write_timing(id, romaji.apply(timing, None) if language == "ja" else timing)
        return True

    def _japanese(self, options: list, found: list, duration: float):
        """(letras em japonês para marcar o tempo, linhas do romaji pronto para mostrar)."""
        def close(japanese):
            return lyrics.close_matches(
                [c for c in found if romaji.has_japanese(c["synced"]) is japanese], duration)

        latin = close(False)
        first = options[0] if len(options) == 1 else None  # letra escolhida ou colada pelo usuário
        if first and not romaji.has_japanese(first.get("synced") or first.get("plain")):
            ready, options = first, close(True) or options
        else:
            ready = latin[0] if latin else None
            if not (first and romaji.has_japanese(first.get("synced") or first.get("plain"))):
                options = close(True) or options
        if not ready or not romaji.has_japanese(options[0].get("synced") or options[0].get("plain")):
            return options, None
        lines = lyrics.parse_lrc(ready.get("synced") or "") or [
            {"text": t.strip(), "start": 0.0, "end": 0.0} for t in ready.get("plain", "").splitlines() if t.strip()]
        return options, lines

    def _align(self, id: str, options: list, language: str, ready: list | None = None) -> dict:
        """Alinha e devolve a letra escolhida (a que melhor encaixa na voz)."""
        song = self.library.dir(id)
        synced = [(o, lrc) for o in options if o.get("synced") and (lrc := lyrics.parse_lrc(o["synced"]))]
        (song / "candidates.json").unlink(missing_ok=True)
        if synced:
            (song / "candidates.json").write_text(json.dumps([lrc for _, lrc in synced], ensure_ascii=False))
        else:
            texts = [t.strip() for t in options[0]["plain"].splitlines() if t.strip()]
            if not texts:
                raise ValueError("letra vazia")
            (song / "lines.txt").write_text("\n".join(texts))
        result = self._hear(id, language)
        found, lrc = options[0], None
        if not synced and not romaji.has_japanese(found["plain"]):
            # texto sem tempos: casa com o que foi ouvido, mais firme que forçar a música inteira
            untimed = [{"text": t, "start": 0.0, "end": 0.0} for t in texts]
            moved = romaji.transfer(sung(result["lines"] or [], result["voiced"]), untimed)
            self.library.write_timing(id, {"source": "palavra" if moved else "espalhada", "offset": 0.0,
                                           "lines": moved or spread(texts, result["voiced"])})
            return found
        if synced:
            found, lrc = synced[result.get("choice") or 0]
            lrc = shifted(lrc, result.get("shift", 0.0))
            texts = [line["text"] for line in lrc]
        timing = choose(result["lines"], lrc, texts, result["voiced"])
        if language != "ja":
            timing = with_speech(timing, result.get("spoken", []))
        self.library.write_timing(id, romaji.apply(timing, ready) if language == "ja" else timing)
        return found
