"""Ponte: não processa nada. Reserva trabalhos para o computador e recebe o resultado."""
import hashlib
import os
import shutil
import threading
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

FILES = ("instrumental.flac", "lead.flac", "backing.flac", "melody.json", "timing.json")
MAX_BYTES = 200 * 1024 * 1024
DONE = ("pronta", "sem_letra", "erro")


def sha256(path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Dispatch:
    """Mesmo contrato do Jobs (add, busy, pending, start), mas quem trabalha é outro."""

    def __init__(self, library, lease: float = 600, clock=time.monotonic):
        self.library, self.lease, self.clock = library, lease, clock
        self._jobs = {}  # id -> fim da reserva (0 = esperando)
        self._lock = threading.RLock()

    def staging(self, id: str):
        self.library.dir(id)  # valida o id
        return self.library.root.parent / "staging" / id

    def add(self, id: str):
        with self._lock:
            if self.busy(id):
                return
            meta = self.library.get(id)
            if not (meta["state"] == "pronta" and self.library.read_timing(id)):
                self.library.update(id, state="fila", error=None)
            self._jobs[id] = 0.0

    def busy(self, id: str) -> bool:
        return self._jobs.get(id, 0.0) > self.clock()

    def pending(self) -> int:
        return len(self._jobs)

    def start(self):
        for meta in self.library.list():
            if meta["state"] not in DONE:
                self.add(meta["id"])

    def claim(self) -> str | None:
        with self._lock:
            for id in list(self._jobs):
                if not self.library.get(id):
                    del self._jobs[id]
                elif not self.busy(id):
                    self._jobs[id] = self.clock() + self.lease
                    return id
            return None

    def holds(self, id: str) -> bool:
        return id in self._jobs and self.library.get(id) is not None

    def beat(self, id: str, state: str) -> bool:
        with self._lock:
            if not self.holds(id):
                return False
            self._jobs[id] = self.clock() + self.lease
            if self.library.get(id)["state"] != "pronta":
                self.library.update(id, state=state)
            return True

    def finish(self, id: str, fields: dict) -> bool:
        with self._lock:
            staging = self.staging(id)
            if not self.holds(id):
                self._jobs.pop(id, None)
                shutil.rmtree(staging, ignore_errors=True)
                return False
            for name in FILES:
                if (staging / name).exists():
                    os.replace(staging / name, self.library.dir(id) / name)
            self.library.update(id, **fields)  # por último: só agora aparece pronta
            shutil.rmtree(staging, ignore_errors=True)
            del self._jobs[id]
            return True


State = Literal["fila", "baixando", "separando", "analisando", "alinhando", "sem_letra", "erro", "pronta"]
Name = Literal[FILES]


class Beat(BaseModel):
    state: State


class Result(BaseModel):
    state: Literal["pronta", "sem_letra", "erro"]
    error: str | None = Field(max_length=300)
    lyrics: dict | None
    art: str | None = Field(max_length=500)


def add_worker_routes(app: FastAPI, library, dispatch: Dispatch):
    """Só o anfitrião chega aqui: o porteiro nega /api/computador a convidado."""
    gone = HTTPException(410, "esse trabalho não vale mais")

    def held(id: str):
        try:
            if dispatch.holds(id):
                return
        except ValueError:
            pass
        raise gone

    @app.post("/api/computador/pegar")
    def claim():
        if not (id := dispatch.claim()):
            return Response(status_code=204)
        folder = library.dir(id)
        return {"meta": library.get(id),
                "files": {n: sha256(folder / n) for n in FILES if (folder / n).exists()}}

    @app.post("/api/computador/{id}/vivo")
    def beat(id: str, new: Beat):
        held(id)
        dispatch.beat(id, new.state)

    @app.get("/api/computador/{id}/arquivo/{name}")
    def download(id: str, name: Name):
        held(id)
        path = library.dir(id) / name
        if not path.exists():
            raise HTTPException(404, "não tenho esse arquivo")
        return FileResponse(path)

    @app.head("/api/computador/{id}/arquivo/{name}")
    def have(id: str, name: Name):
        held(id)
        path = dispatch.staging(id) / name
        return Response(headers={"X-Sha256": sha256(path) if path.exists() else ""})

    @app.put("/api/computador/{id}/arquivo/{name}")
    async def upload(id: str, name: Name, request: Request):
        held(id)
        folder = dispatch.staging(id)
        folder.mkdir(parents=True, exist_ok=True)
        part, size = folder / f"{name}.parte", 0
        with part.open("wb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    part.unlink()
                    raise HTTPException(413, "arquivo grande demais")
                file.write(chunk)
        os.replace(part, folder / name)

    @app.post("/api/computador/{id}/pronto")
    def done(id: str, result: Result):
        try:
            if dispatch.finish(id, result.model_dump()):
                return
        except ValueError:
            pass
        raise gone
