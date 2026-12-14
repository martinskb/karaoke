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

from . import timing_edit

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

    def _save(self, folder: Path, name: str, data) -> Path:
        """Backup .bak com data e hora, depois troca o arquivo de forma atômica, mantendo dono e permissão."""
        source = folder / name
        info = source.stat()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        for n in range(20):
            backup = folder / f"{name}.{stamp}{'' if n == 0 else f'-{n + 1}'}.bak"
            try:
                out = open(backup, "xb")
                break
            except FileExistsError:
                continue
        else:
            raise StoreError("não consegui criar o backup")
        with out, open(source, "rb") as src:
            shutil.copyfileobj(src, out)
        shutil.copystat(source, backup)
        self._same_owner(backup, info)
        tmp = folder / f"{name}.mcp-tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, stat.S_IMODE(info.st_mode))
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(json.dumps(data, ensure_ascii=False))
        self._same_owner(tmp, info)
        os.replace(tmp, source)
        return backup

    def read_timing(self, song_id: str) -> dict:
        folder = self._dir(song_id)
        timing = self._read(folder, "timing.json")
        if not isinstance(timing, dict) or not isinstance(timing.get("lines"), list):
            raise StoreError("música sem timing.json")
        return {
            "id": song_id, "source": timing.get("source"), "offset": timing.get("offset"),
            "lines": [{"index": i, "text": line.get("text"), "start": line.get("start"), "end": line.get("end"),
                       "singers": line.get("singers"), "words": line.get("words", [])}
                      for i, line in enumerate(timing["lines"])],
        }

    def update_timing_text(self, song_id: str, replacements: list, dry_run: bool = False) -> dict:
        if not isinstance(replacements, list) or not replacements or len(replacements) > 50:
            raise StoreError("informe de 1 a 50 trocas")
        folder = self._dir(song_id)
        timing = self._read(folder, "timing.json")
        if not isinstance(timing, dict) or not isinstance(timing.get("lines"), list):
            raise StoreError("música sem timing.json")
        try:
            new, report = timing_edit.apply(timing, replacements)
        except (timing_edit.EditError, KeyError, TypeError) as error:
            raise StoreError(f"nada foi gravado: {error}")
        report.update(id=song_id, timing_changed=False, backup=None, dry_run=bool(dry_run))
        if report["changed"] and not dry_run:
            report["backup"] = self._save(folder, "timing.json", new).name
            report["timing_changed"] = True
        report["note"] = ("Só o texto mudou; start, end e probability foram mantidos. "
                          "Nada foi apagado e nenhum realinhamento foi pedido.")
        return report

    def _timing_for_edit(self, song_id: str):
        folder = self._dir(song_id)
        timing = self._read(folder, "timing.json")
        if not isinstance(timing, dict) or not isinstance(timing.get("lines"), list):
            raise StoreError("música sem timing.json")
        return folder, timing

    def add_timing_line(self, song_id: str, text: str, start, end, after_index=None, dry_run: bool = False) -> dict:
        folder, timing = self._timing_for_edit(song_id)
        try:
            new, report = timing_edit.add_line(timing, text, start, end, after_index)
        except (timing_edit.EditError, KeyError, TypeError) as error:
            raise StoreError(f"nada foi gravado: {error}")
        report.update(id=song_id, timing_changed=False, backup=None, dry_run=bool(dry_run), lines_after=len(new["lines"]))
        if not dry_run:
            report["backup"] = self._save(folder, "timing.json", new).name
            report["timing_changed"] = True
        report["note"] = ("Linha nova inserida; os tempos das outras linhas não mudaram. "
                          "Nada foi apagado e nenhum realinhamento foi pedido. Os tempos da linha nova são os que você informou.")
        return report

    def delete_timing_line(self, song_id: str, line_index=None, old_text=None, dry_run: bool = False) -> dict:
        folder, timing = self._timing_for_edit(song_id)
        try:
            new, report = timing_edit.delete_line(timing, line_index, old_text)
        except (timing_edit.EditError, KeyError, TypeError) as error:
            raise StoreError(f"nada foi gravado: {error}")
        report.update(id=song_id, timing_changed=False, backup=None, dry_run=bool(dry_run))
        if report["found"] and not dry_run:
            report["backup"] = self._save(folder, "timing.json", new).name
            report["timing_changed"] = True
        report["note"] = ("Só uma linha da letra foi removida do timing.json; as outras linhas mantêm os tempos "
                          "(os índices depois dela diminuem em 1). Nenhum arquivo foi apagado e nenhum realinhamento foi pedido.")
        return report

    def set_line_singer(self, song_id: str, assignments: list, dry_run: bool = False) -> dict:
        if not isinstance(assignments, list) or not assignments or len(assignments) > 200:
            raise StoreError("informe de 1 a 200 itens em assignments")
        folder, timing = self._timing_for_edit(song_id)
        try:
            new, report = timing_edit.set_singers(timing, assignments)
        except (timing_edit.EditError, KeyError, TypeError) as error:
            raise StoreError(f"nada foi gravado: {error}")
        report.update(id=song_id, timing_changed=False, backup=None, dry_run=bool(dry_run))
        if report["changed_lines"] and not dry_run:
            report["backup"] = self._save(folder, "timing.json", new).name
            report["timing_changed"] = True
        report["note"] = ("Só o campo 'singers' das linhas foi mexido; texto, start, end, probability e palavras ficaram iguais. "
                          "Nenhum realinhamento foi pedido.")
        return report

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

        backup = self._save(folder, "meta.json", meta)
        return {
            "id": song_id,
            "backup": backup.name,
            "timing_changed": False,
            "note": "Só o texto da letra foi salvo. A sincronia (timing.json) não foi tocada; "
                    "a tela só mostra a letra nova depois que o computador realinhar a música.",
        }
