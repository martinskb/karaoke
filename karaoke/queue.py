import json
import os
import secrets
import threading
from pathlib import Path

PER_OWNER = 3
TOTAL = 20


class Full(Exception):
    pass


class Queue:
    """Pedidos que ainda estão baixando. owner None é o anfitrião (o próprio PC)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _read(self) -> list:
        return json.loads(self.path.read_text()) if self.path.exists() else []

    def _write(self, items: list):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False))
        os.replace(tmp, self.path)

    def add(self, song_id: str, name: str, owner, screen: str = "") -> dict:
        with self._lock:
            items = self._read()
            if len(items) >= TOTAL:
                raise Full("já tem muita música baixando; espere um pouco")
            if owner and sum(i["owner"] == owner for i in items) >= PER_OWNER:
                raise Full(f"você já tem {PER_OWNER} músicas baixando; espere uma terminar")
            item = {"item": secrets.token_urlsafe(8), "song_id": song_id, "name": name, "owner": owner, "screen": screen}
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
