import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from karaoke.timing import apply_heard, heard_key, stamp, tidy, voiced_from_melody

ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
VERSIONS = 10  # sincronias antigas guardadas por música
BURST = 120  # s: ajustes seguidos contam como uma versão só


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # API e fila gravam o mesmo meta.json

    def dir(self, id: str) -> Path:
        if not ID_RE.fullmatch(id):
            raise ValueError(f"id inválido: {id!r}")
        return self.root / id

    def _read(self, path: Path):
        return json.loads(path.read_text()) if path.exists() else None

    def _write(self, path: Path, data):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        os.replace(tmp, path)

    def create(self, meta: dict) -> dict:
        with self._lock:
            if found := self.get(meta["id"]):
                return found
            self.dir(meta["id"]).mkdir(exist_ok=True)
            self._write(self.dir(meta["id"]) / "meta.json", meta)
            return meta

    def get(self, id: str):
        return self._read(self.dir(id) / "meta.json")

    def list(self) -> list:
        return [self._read(p) for p in sorted(self.root.glob("*/meta.json"), key=os.path.getmtime)]

    def update(self, id: str, **fields) -> dict:
        with self._lock:
            path = self.dir(id) / "meta.json"
            meta, added = self.get(id) | fields, path.stat().st_mtime
            self._write(path, meta)
            os.utime(path, (added, added))  # a lista segue a ordem de chegada: mexer numa música não a muda de lugar
            return meta

    def delete(self, id: str):
        with self._lock:
            shutil.rmtree(self.dir(id), ignore_errors=True)

    def read_timing(self, id: str):
        return self._read(self.dir(id) / "timing.json")

    def write_timing(self, id: str, timing: dict):
        """Toda sincronia salva (editor, celular, MCP, processamento) passa pelo ajuste do enchimento."""
        try:
            melody = self._read(self.dir(id) / "melody.json")
            voiced = voiced_from_melody(melody["midi"], melody["hop"]) if melody and timing.get("lines") else None
        except (ValueError, KeyError, TypeError):  # melodia ilegível não impede de salvar a sincronia
            voiced = None
        if voiced is not None:
            tidied = tidy(timing["lines"], voiced, strict=False, least=0.5)
            # o que já foi ouvido na voz vale mais que a conta feita aqui
            timing = timing | {"lines": [a if a.get("ouvida") == heard_key(a) else b for a, b in zip(timing["lines"], tidied)]}
        with self._lock:
            old = self.read_timing(id)
            if old and old != timing:
                self._keep(id, old)
            self._write(self.dir(id) / "timing.json", timing)

    def hear(self, id: str, found: dict):
        """Aplica os tempos ouvidos na voz à letra de agora; frase editada enquanto isso fica como a pessoa deixou."""
        with self._lock:
            if timing := self.read_timing(id):
                self.write_timing(id, timing | {"lines": apply_heard(timing["lines"], found)})

    def _keep(self, id: str, timing: dict, always: bool = False):
        path = self.dir(id) / "versoes.json"
        kept = self._read(path) or []
        if kept and not always and time.time() - kept[-1]["quando"] < BURST:
            return
        kept.append({"quando": time.time(), "timing": timing})
        if len(kept) > VERSIONS:
            del kept[1]  # a primeira, feita pelo computador, nunca se perde
        self._write(path, kept)

    def drop_timing(self, id: str):
        """Tira a sincronia para refazer, guardando a atual."""
        with self._lock:
            if old := self.read_timing(id):
                self._keep(id, old, always=True)
                (self.dir(id) / "timing.json").unlink()

    def previous_timing(self, id: str) -> dict | None:
        """Volta à sincronia anterior; None se não há."""
        with self._lock:
            path = self.dir(id) / "versoes.json"
            if not (kept := self._read(path)):
                return None
            timing = kept.pop()["timing"]
            timing["lines"] = [stamp(line) for line in timing["lines"]]  # quem desfaz quer estes tempos, não ouvir de novo
            self._write(path, kept)
            self._write(self.dir(id) / "timing.json", timing)
            return timing

    def recover(self, id: str) -> bool:
        """A letra nova não deu certo: a música volta a tocar com a sincronia de antes."""
        with self._lock:
            meta = self.get(id)
            if not meta or meta["state"] not in ("erro", "sem_letra") or self.read_timing(id) or not self.previous_timing(id):
                return False
            self.update(id, state="pronta", error="a letra nova não deu certo; voltei à anterior")
            return True

    # ---- uso e notas: fora do meta.json, que o computador regrava e cuja data ordena a lista

    def usage(self, id: str) -> dict:
        return {"vezes": 0, "favorita": False} | (self._read(self.dir(id) / "uso.json") or {})

    def set_usage(self, id: str, **fields) -> dict:
        with self._lock:
            use = self.usage(id) | fields
            self._write(self.dir(id) / "uso.json", use)
            return use

    def played(self, id: str):
        with self._lock:
            self.set_usage(id, vezes=self.usage(id)["vezes"] + 1)

    def scores(self, id: str) -> list:
        return self._read(self.dir(id) / "notas.json") or []

    def add_score(self, id: str, name: str, score: int) -> list:
        """As 5 melhores notas, uma por pessoa."""
        with self._lock:
            best = {s["nome"].casefold(): s for s in self.scores(id)}
            if score > best.get(name.casefold(), {"nota": -1})["nota"]:
                best[name.casefold()] = {"nome": name, "nota": score}
            top = sorted(best.values(), key=lambda s: -s["nota"])[:5]
            self._write(self.dir(id) / "notas.json", top)
            return top
