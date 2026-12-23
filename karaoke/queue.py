import json
import os
import secrets
import threading
import time
from pathlib import Path

PER_OWNER = 3
TOTAL = 20


class Full(Exception):
    pass


class Queue:
    """Lista por tela: a dos pedidos baixando e a de quem vai cantar. owner None é o anfitrião (o próprio PC)."""

    def __init__(self, path: Path, doing: str = "baixando", hours: float | None = None):
        self.path, self.doing = Path(path), doing
        self.hours = hours  # validade: a vez de ontem não aparece hoje
        self._lock = threading.RLock()

    def _read(self) -> list:
        items = json.loads(self.path.read_text()) if self.path.exists() else []
        return [i for i in items if not self.hours or time.time() - i.get("at", 0) < self.hours * 3600]

    def _write(self, items: list):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False))
        os.replace(tmp, self.path)

    def add(self, song_id: str, name: str, owner, screen: str = "") -> dict:
        with self._lock:
            items = self._read()
            if len(items) >= TOTAL:
                raise Full(f"já tem muita música {self.doing}; espere um pouco")
            if owner and sum(i["owner"] == owner for i in items) >= PER_OWNER:
                raise Full(f"você já tem {PER_OWNER} músicas {self.doing}; espere uma terminar")
            item = {"item": secrets.token_urlsafe(8), "song_id": song_id, "name": name, "owner": owner, "screen": screen, "at": time.time()}
            self._write([*items, item])
            return {k: item[k] for k in ("item", "song_id", "name")}

    def remove(self, item_id: str, owner=None, screen: str | None = None) -> bool:
        with self._lock:
            items = self._read()
            keep = [i for i in items if i["item"] != item_id or (owner and i["owner"] != owner)
                    or (screen is not None and i.get("screen", "") != screen)]
            self._write(keep)
            return len(keep) < len(items)

    def songs(self) -> set:
        return {i["song_id"] for i in self._read()}

    def drop_song(self, song_id: str):
        with self._lock:
            self._write([i for i in self._read() if i["song_id"] != song_id])

    def view(self, owner, screen: str = "") -> list:
        return [
            {"item": i["item"], "song_id": i["song_id"], "name": i["name"],
             "mine": owner is not None and i["owner"] == owner}
            for i in self._read() if i.get("screen", "") == screen
        ]
