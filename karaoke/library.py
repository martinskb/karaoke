import json
import os
import re
import shutil
import threading
from pathlib import Path
from karaoke.timing import tidy, voiced_from_melody

ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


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
            meta = self.get(id) | fields
            self._write(self.dir(id) / "meta.json", meta)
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
            timing = timing | {"lines": tidy(timing["lines"], voiced, strict=False, least=0.5)}
        self._write(self.dir(id) / "timing.json", timing)
