"""Acesso à pasta das músicas. Tudo que o servidor MCP lê ou grava passa por aqui.

Regras de segurança:
- só entra pasta cujo nome é um ID de 11 caracteres (sem "..", barra ou caminho absoluto);
- link simbólico nunca é seguido, nem na pasta da música nem no arquivo;
- só `meta.json` é gravado (campo `lyrics`); `timing.json` é só lido;
- antes de gravar, o original vira `meta.json.AAAAMMDD-HHMMSS.bak`.
"""
import json
import os
import re
import shutil
import stat
from datetime import datetime
from pathlib import Path

ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
MAX_FILE = 5_000_000
MAX_LYRICS = 100_000


class StoreError(Exception):
    pass


class Store:
    def __init__(self, root: Path):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise StoreError(f"pasta raiz inválida: {root}")

    def _dir(self, song_id: str) -> Path:
        if not isinstance(song_id, str) or not ID_RE.fullmatch(song_id):
            raise StoreError("id inválido")
        path = self.root / song_id
        if path.is_symlink() or not path.is_dir():
            raise StoreError("música não encontrada")
        if path.resolve(strict=True).parent != self.root:
            raise StoreError("música fora da pasta raiz")
        return path

    def _read(self, folder: Path, name: str):
        path = folder / name
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        except OSError:
            raise StoreError(f"{name} não pode ser lido")
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                raise StoreError(f"{name} inválido")
            try:
                return json.loads(file.read().decode("utf-8"))
            except ValueError:
                raise StoreError(f"{name} corrompido")

    def list_songs(self) -> list:
        songs = []
        with os.scandir(self.root) as entries:
            for entry in entries:
                if not ID_RE.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
                    continue
                try:
                    folder = self._dir(entry.name)
                    meta = self._read(folder, "meta.json")
                except StoreError:
                    continue
                if not isinstance(meta, dict):
                    continue
                lyrics = meta.get("lyrics") or {}
                songs.append({
                    "id": entry.name,
                    "title": meta.get("title"),
                    "channel": meta.get("channel"),
                    "language": meta.get("language"),
                    "state": meta.get("state"),
                    "has_lyrics": bool(lyrics.get("plain") or lyrics.get("synced")),
                })
        return sorted(songs, key=lambda s: (s["title"] or "").lower())

    def read_lyrics(self, song_id: str) -> dict:
        folder = self._dir(song_id)
        meta = self._read(folder, "meta.json")
        if not isinstance(meta, dict):
            raise StoreError("música sem meta.json")
        lyrics = meta.get("lyrics") or {}
        timing = self._read(folder, "timing.json")
        screen = [line.get("text", "") for line in (timing or {}).get("lines", []) if isinstance(line, dict)]
        return {
            "id": song_id,
            "title": meta.get("title"),
            "language": meta.get("language"),
            "source_name": lyrics.get("name"),
            "plain": lyrics.get("plain") or "",
            "synced": lyrics.get("synced"),
            "screen_lines": screen,
        }

    @staticmethod
    def _same_owner(path: Path, info):
        """Rodando como root, devolve o dono original, para a ponte continuar mexendo no arquivo."""
        if os.geteuid() == 0:
            os.chown(path, info.st_uid, info.st_gid)

    def update_lyrics(self, song_id: str, plain: str, synced: str | None = None) -> dict:
        if not isinstance(plain, str) or not plain.strip():
            raise StoreError("letra vazia")
        if len(plain) > MAX_LYRICS or (synced is not None and len(synced) > MAX_LYRICS):
            raise StoreError("letra grande demais")
        if "\x00" in plain or "\x00" in (synced or ""):
            raise StoreError("caractere inválido")
        folder = self._dir(song_id)
        meta = self._read(folder, "meta.json")
        if not isinstance(meta, dict):
            raise StoreError("música sem meta.json")
        old = meta.get("lyrics") or {"synced": None, "plain": "", "name": "corrigida via MCP"}
        new = {**old, "plain": plain}
        if synced is not None:
            new["synced"] = synced or None
        meta["lyrics"] = new

        source = folder / "meta.json"
        backup = folder / f"meta.json.{datetime.now():%Y%m%d-%H%M%S}.bak"
        try:
            with open(backup, "xb") as out, open(source, "rb") as src:
                shutil.copyfileobj(src, out)
        except FileExistsError:
            raise StoreError("já houve uma gravação neste segundo; tente de novo")
        shutil.copystat(source, backup)
        tmp = folder / "meta.json.mcp-tmp"
        info = source.stat()
        mode = stat.S_IMODE(info.st_mode)
        self._same_owner(backup, info)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(json.dumps(meta, ensure_ascii=False))
        self._same_owner(tmp, info)
        os.replace(tmp, source)
        return {
            "id": song_id,
            "backup": backup.name,
            "timing_changed": False,
            "note": "Só o texto da letra foi salvo. A sincronia (timing.json) não foi tocada; "
                    "a tela só mostra a letra nova depois que o computador realinhar a música.",
        }
