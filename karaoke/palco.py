"""O palco de cada tela: o que está tocando, os toques do celular e a vez de quem vai cantar."""
import asyncio
import threading
import time
from collections import defaultdict, deque
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from karaoke.queue import Full, Queue

WAIT = 20  # s que a tela espera por um toque antes de perguntar de novo
SongId = Field(pattern=r"^[A-Za-z0-9_-]{11}$")


class Touch(BaseModel):
    acao: Literal["pausa", "encerrar", "voz", "tom", "velocidade"]
    valor: int | None = Field(default=None, ge=-6, le=120)


class Now(BaseModel):
    song_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{11}$")
    nome: str = Field(default="", max_length=30)
    pausado: bool = False
    tom: int = Field(default=0, ge=-6, le=6)
    velocidade: int = Field(default=100, ge=70, le=120)
    voz: int = Field(default=0, ge=0, le=2)  # instrumental, apoio, original
    pos: float = Field(default=0, ge=0, le=7200)  # s da música: o celular mostra a mesma frase


class Turn(BaseModel):
    song_id: str = SongId
    name: str = Field(max_length=30, pattern=r"\S")


class Stage:
    """Uma por tela, só na memória: se o servidor reinicia, a tela avisa de novo."""

    def __init__(self, clock=time.monotonic):
        self.clock, self._lock = clock, threading.Lock()
        self.count, self.touches, self.now, self.seen, self.told = 0, deque(maxlen=20), None, None, 0.0

    def touch(self, action: str, value: int | None):
        with self._lock:
            self.count += 1
            self.touches.append({"n": self.count, "acao": action, "valor": value})

    def after(self, n: int) -> list:
        self.seen = self.clock()
        with self._lock:
            return [t for t in self.touches if t["n"] > n]

    def playing(self) -> dict | None:
        alive = self.seen is not None and self.clock() - self.seen < 2 * WAIT + 5  # TV desligada no meio da música
        if not alive or not self.now:
            return None
        gone = 0 if self.now.get("pausado") else (self.clock() - self.told) * self.now.get("velocidade", 100) / 100
        return self.now | {"pos": round(self.now.get("pos", 0) + gone, 2)}


def add_routes(app: FastAPI, library, turns: Queue):
    stages = defaultdict(Stage)
    app.state.playing = lambda screen: stages[screen].playing()

    def ready(id: str) -> bool:
        return (library.get(id) or {}).get("state") == "pronta"

    @app.get("/api/palco")
    async def listen(request: Request, n: int = -1):
        stage = stages[request.state.screen]
        end = time.monotonic() + WAIT
        if n < 0 or n > stage.count:  # chegou agora, ou o servidor reiniciou: toque velho não vale
            stage.after(stage.count)
            return {"n": stage.count, "toques": []}
        while not (new := stage.after(n)) and time.monotonic() < end:
            await asyncio.sleep(0.1)
        return {"n": new[-1]["n"] if new else n, "toques": new}

    @app.post("/api/palco")
    def touch(request: Request, new: Touch):
        stage = stages[request.state.screen]
        if not stage.playing():
            raise HTTPException(409, "nada tocando nessa tela agora")
        stage.touch(new.acao, new.valor)

    @app.post("/api/palco/agora")
    def tell(request: Request, new: Now):
        stage = stages[request.state.screen]
        before, stage.seen = stage.now, stage.clock()
        stage.told = stage.seen
        song = library.get(new.song_id) if new.song_id else None
        stage.now = song and new.model_dump() | {"title": song["title"], "art": song.get("art"), "cores": song.get("cores")}
        if song and (before or {}).get("song_id") != new.song_id:
            library.played(new.song_id)

    @app.get("/api/vez")
    def view(request: Request):
        entries = []
        for entry in turns.view(request.state.owner, request.state.screen):
            if ready(entry["song_id"]):
                song = library.get(entry["song_id"])
                entries.append(entry | {k: song.get(k) for k in ("title", "channel", "art", "cores")})
        return entries

    @app.post("/api/vez")
    def enter(request: Request, new: Turn):
        if not ready(new.song_id):
            raise HTTPException(409, "essa música ainda não está pronta")
        try:
            return turns.add(new.song_id, new.name.strip(), request.state.owner, request.state.screen)
        except Full as error:
            raise HTTPException(409, str(error))

    @app.delete("/api/vez/{item}")
    def leave(request: Request, item: str):
        if not turns.remove(item, request.state.owner, request.state.screen if request.state.tv else None):
            raise HTTPException(404, "essa não é a sua vez ou ela já passou")
