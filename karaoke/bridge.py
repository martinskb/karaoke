"""Ponte: não processa nada. Reserva trabalhos para o computador e recebe o resultado."""
import hashlib
import json
import logging
import os
import secrets
import shutil
import threading
import time
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from karaoke.timing import unheard

log = logging.getLogger(__name__)

FILES = ("instrumental.flac", "lead.flac", "backing.flac", "melody.json", "timing.json", "tv.m4a", "apoio.m4a", "guia.m4a",
         "coro.m4a", "voz.m4a", "ouvido.json")
MAX_BYTES = 200 * 1024 * 1024
DONE = ("pronta", "sem_letra", "erro")


def sha256(path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Dispatch:
    """Mesmo contrato do Jobs (add, busy, pending, start), mas quem trabalha é outro."""

    TRIES = 3

    def __init__(self, library, lease: float = 90, clock=time.monotonic):
        self.library, self.lease, self.clock = library, lease, clock
        self._jobs = {}  # id -> {"until": fim da reserva, "token": quem pegou, "tries": quantas vezes}
        self.seen = None  # último sinal do computador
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
            # pedido novo: o que sobrou da reserva anterior não vale mais
            shutil.rmtree(self.staging(id), ignore_errors=True)
            self._jobs[id] = {"until": 0.0, "token": None, "tries": 0}

    def listen(self, id: str, wait: float = 0, order: int = -1):
        """Pede ao computador que ouça as frases novas e acerte o tempo das palavras. wait: junta edições seguidas."""
        with self._lock:
            if not self._playable(id) or not unheard(self.library.read_timing(id)):
                return
            if self.busy(id):
                self._jobs[id]["again"] = True
                return
            shutil.rmtree(self.staging(id), ignore_errors=True)
            self._jobs[id] = {"until": 0.0, "token": None, "tries": 0, "refresh": True, "order": order, "after": self.clock() + wait}

    def listening(self, id: str) -> bool:
        return id in self._jobs and self._playable(id) and self.online()

    def busy(self, id: str) -> bool:
        return id in self._jobs and self._jobs[id]["until"] > self.clock()

    def pending(self) -> int:
        return sum(not job.get("refresh") for job in self._jobs.values())

    def start(self):
        for meta in self.library.list():
            # música pronta de antes da TV: volta ao computador só para ganhar o áudio leve
            old = meta["state"] == "pronta" and not (self.library.dir(meta["id"]) / "voz.m4a").exists()
            if meta["state"] not in DONE or old:
                self.add(meta["id"])
                if old:  # só enfeite: não conta no limite nem passa na frente de pedido
                    self._jobs[meta["id"]] |= {"refresh": True, "order": 1}

    def _playable(self, id: str) -> bool:
        return self.library.get(id)["state"] == "pronta" and bool(self.library.read_timing(id))

    def online(self) -> bool:
        # ocioso ele pede trabalho a cada 10 s; ocupado, avisa a cada 5 s
        return self.seen is not None and self.clock() - self.seen < 30

    def reserve(self, id: str) -> str | None:
        """Reserva uma música específica (importação)."""
        with self._lock:
            if self.busy(id):
                return None
            self.add(id)
            self._jobs[id].update(until=self.clock() + self.lease, token=secrets.token_hex(16), tries=1)
            return self._jobs[id]["token"]

    def claim(self) -> tuple[str, str] | None:
        with self._lock:
            self.seen = self.clock()
            for id, job in sorted(self._jobs.items(), key=lambda pair: pair[1].get("order", 0)):
                meta = self.library.get(id)
                if not meta:
                    del self._jobs[id]
                elif self.busy(id) or job.get("after", 0) > self.clock():
                    continue
                elif job["tries"] >= self.TRIES:
                    del self._jobs[id]
                    if meta["state"] != "pronta":
                        self.library.update(id, state="erro", error="o computador não conseguiu preparar")
                        self.library.recover(id)
                else:
                    job.update(until=self.clock() + self.lease, token=secrets.token_hex(16), tries=job["tries"] + 1, heard=self._playable(id))
                    return id, job["token"]
            return None

    def holds(self, id: str, token: str) -> bool:
        job = self._jobs.get(id)
        return bool(job and job["token"] and job["token"] == token and self.library.get(id))

    def beat(self, id: str, token: str, state: str) -> bool:
        with self._lock:
            if not self.holds(id, token):
                return False
            self.seen = self.clock()
            self._jobs[id]["until"] = self.clock() + self.lease
            if self.library.get(id)["state"] != "pronta":
                self.library.update(id, state=state)
            return True

    def finish(self, id: str, token: str, fields: dict) -> bool:
        with self._lock:
            if not self.holds(id, token):
                return False
            staging, had = self.staging(id), self._playable(id)
            for name in FILES:
                if name == "ouvido.json" or (name == "timing.json" and (had or fields["state"] != "pronta")):
                    continue  # a letra daqui pode ter sido editada no meio: só os tempos ouvidos entram, frase a frase
                if (staging / name).exists():
                    os.replace(staging / name, self.library.dir(id) / name)
            if self._playable(id) and fields["state"] != "pronta":  # refazer falhou: segue tocando
                fields = {"art": fields["art"] or self.library.get(id).get("art")}
            if had:  # a referência pode ter sido trocada aqui enquanto o computador trabalhava
                fields = {k: v for k, v in fields.items() if k != "lyrics"}
            self.library.update(id, **fields)  # por último: só agora aparece pronta
            self.library.recover(id)
            if had and (staging / "ouvido.json").exists():
                try:
                    self.library.hear(id, json.loads((staging / "ouvido.json").read_text()))
                except (ValueError, KeyError, TypeError, AttributeError) as error:  # sem isso a letra só fica como estava
                    log.warning("tempos ouvidos de %s ilegíveis: %s", id, error)
            shutil.rmtree(staging, ignore_errors=True)
            job = self._jobs.pop(id)
            if job.get("again") or not job.get("heard"):  # editada no meio, ou acabou de ficar pronta
                self.listen(id, order=-1 if job.get("again") else 1)
            return True


# o sinal de vida só diz em que passo está; quem declara o fim é o "pronto"
State = Literal["fila", "baixando", "separando", "analisando", "alinhando"]
Name = Literal[FILES]


class Beat(BaseModel):
    state: State


class Import(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    title: str = Field(max_length=300)
    channel: str = Field(max_length=300)
    duration: float = Field(gt=0, le=900)
    language: Literal["pt", "en", "ja"]


class Result(BaseModel):
    state: Literal["pronta", "sem_letra", "erro"]
    error: str | None = Field(max_length=300)
    lyrics: dict | None
    art: str | None = Field(max_length=500)


def add_worker_routes(app: FastAPI, library, dispatch: Dispatch):
    """Só o anfitrião chega aqui: o porteiro nega /api/computador a convidado."""
    gone = HTTPException(410, "esse trabalho não vale mais")

    def held(id: str, token: str):
        try:
            if dispatch.holds(id, token):
                return
        except ValueError:
            pass
        raise gone

    @app.post("/api/computador/pegar")
    def claim():
        if not (job := dispatch.claim()):
            return Response(status_code=204)
        id, token = job
        folder = library.dir(id)
        return {"token": token, "meta": library.get(id),
                "files": {n: sha256(folder / n) for n in FILES if (folder / n).exists()}}

    @app.post("/api/computador/importar")
    def bring(song: Import):
        found = library.get(song.id)
        if found and found["state"] in ("pronta", "sem_letra"):
            raise HTTPException(409, "essa já está aqui")
        library.create(song.model_dump() | {"state": "fila", "error": None, "lyrics": None, "art": None})
        if not (token := dispatch.reserve(song.id)):
            raise HTTPException(409, "essa está sendo preparada")
        return {"token": token}

    @app.post("/api/computador/{id}/vivo")
    def beat(id: str, new: Beat, x_reserva: str = Header("")):
        held(id, x_reserva)
        dispatch.beat(id, x_reserva, new.state)

    @app.get("/api/computador/{id}/arquivo/{name}")
    def download(id: str, name: Name, x_reserva: str = Header("")):
        held(id, x_reserva)
        path = library.dir(id) / name
        if not path.exists():
            raise HTTPException(404, "não tenho esse arquivo")
        return FileResponse(path)

    @app.head("/api/computador/{id}/arquivo/{name}")
    def have(id: str, name: Name, x_reserva: str = Header("")):
        held(id, x_reserva)
        path = dispatch.staging(id) / name
        return Response(headers={"X-Sha256": sha256(path) if path.exists() else ""})

    @app.put("/api/computador/{id}/arquivo/{name}")
    async def upload(id: str, name: Name, request: Request, x_reserva: str = Header("")):
        held(id, x_reserva)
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
        held(id, x_reserva)  # a reserva pode ter mudado durante o envio
        os.replace(part, folder / name)

    @app.post("/api/computador/{id}/pronto")
    def done(id: str, result: Result, x_reserva: str = Header("")):
        try:
            if dispatch.finish(id, x_reserva, result.model_dump()):
                return
        except ValueError:
            pass
        raise gone
