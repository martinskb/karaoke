"""Porteiro do modo rede e rotas da fila. O PC (loopback) é o anfitrião; o resto é convidado."""
import ipaddress
import re
import secrets
import time
from collections import defaultdict, deque
from typing import Literal

import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from karaoke import youtube
from karaoke.queue import Full

# tudo que não está aqui é negado ao convidado
GUEST_ROUTES = [
    ("GET", r"/(celular\.(html|js|css)|palette\.js|title\.js)"),
    ("GET", r"/fonts/[\w-]+\.woff2"),
    ("GET", r"/api/(search|queue|status)"),
    ("POST", r"/api/queue"),
    ("DELETE", r"/api/queue/[\w-]+"),
]
MAX_PREPARING = 10
SEARCHES_PER_MINUTE = 10
NEW_SONGS_PER_HOUR = 5


def allow(recent: deque, limit: int, seconds: int) -> bool:
    now = time.monotonic()
    while recent and now - recent[0] > seconds:
        recent.popleft()
    if len(recent) >= limit:
        return False
    recent.append(now)
    return True


class NewEntry(BaseModel):
    song_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    name: str = Field(max_length=30, pattern=r"\S")
    language: Literal["pt", "en", "ja"] = "pt"


class Invite:
    """O código do QR: ligado e desligado pelo anfitrião, e com validade."""

    HOURS = 6

    def __init__(self):
        self._code, self._until, self.off = None, 0.0, False

    def open(self):
        self._code, self._until, self.off = secrets.token_urlsafe(16), time.time() + self.HOURS * 3600, False

    def close(self):
        self._code, self.off = None, True

    def code(self) -> str | None:
        return self._code if self._code and time.time() < self._until else None

    @property
    def until(self) -> float:
        return self._until

    def matches(self, text: str) -> bool:
        code = self.code()
        return bool(code) and secrets.compare_digest(text.encode(), code.encode())


def is_host(request: Request, key: str | None = None) -> bool:
    if key:  # na ponte, quem manda é quem tem a chave
        return secrets.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {key}".encode())
    try:  # só o IP da conexão; cabeçalhos como X-Forwarded-For não contam
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def add_gate(app: FastAPI, lan, invite: Invite, key: str | None = None):
    searches = defaultdict(deque)

    def denied(message="leia o QR code de novo", status=403):
        return JSONResponse({"detail": message}, status_code=status)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        request.state.owner = None
        path = request.url.path
        if not is_host(request, key) and not (lan and path == "/entrar"):
            if not lan or not invite.matches(request.cookies.get("sessao", "")):
                return denied()
            if not any(request.method == m and re.fullmatch(p, path) for m, p in GUEST_ROUTES):
                return denied("só no computador do karaokê")
            # o convidado é o aparelho na rede: cookie dá para inventar, o IP não
            request.state.owner = request.client.host
            if path == "/api/search" and not allow(searches[request.client.host], SEARCHES_PER_MINUTE, 60):
                return denied("muitas buscas; espere um minuto", 429)
        return await call_next(request)


def add_routes(app: FastAPI, library, jobs, queue, lan, invite: Invite):
    new_songs = defaultdict(deque)

    @app.get("/api/status")
    def status(request: Request):
        # sem ponte, quem responde é o próprio computador
        on = jobs.online() if hasattr(jobs, "online") else True
        if request.state.owner:
            return {"computer": on}
        return {"computer": on, "you": request.client.host}

    @app.get("/entrar")
    def enter(c: str = ""):
        if not lan or not invite.matches(c):
            raise HTTPException(403, "leia o QR code de novo")
        response = RedirectResponse("/celular.html", status_code=303)
        response.set_cookie("sessao", c, max_age=Invite.HOURS * 3600, httponly=True, samesite="strict")
        return response

    @app.get("/api/room")
    def room():
        if not lan:
            return None
        if not invite.code():
            return {"open": False, "off": invite.off}
        url = f"http://{lan['ip']}:{lan['port']}/entrar?c={invite.code()}"
        return {"open": True, "url": url, "until": invite.until,
                "qr": segno.make(url).svg_data_uri(scale=5, border=2)}

    @app.post("/api/room")
    def open_room():
        if lan:
            invite.open()
        return room()

    @app.delete("/api/room")
    def close_room():
        invite.close()
        return room()

    @app.get("/api/queue")
    def view(request: Request):
        entries = []
        for entry in queue.view(request.state.owner):
            if song := library.get(entry["song_id"]):
                entries.append(entry | {k: song.get(k) for k in ("title", "state", "art")})
        return entries

    @app.post("/api/queue")
    def enqueue(request: Request, new: NewEntry):
        owner = request.state.owner
        known = library.get(new.song_id)
        if owner and not known and jobs.pending() >= MAX_PREPARING:
            raise HTTPException(429, "muitas músicas preparando; espere um pouco")
        try:  # a vaga é reservada antes de baixar qualquer coisa
            item = queue.add(new.song_id, new.name.strip(), owner)
        except Full as error:
            raise HTTPException(409, str(error))
        if known:
            return item
        if owner and not allow(new_songs[owner], NEW_SONGS_PER_HOUR, 3600):
            queue.remove(item["item"])
            raise HTTPException(429, "muitas músicas novas; peça uma que já está no karaokê ou espere")
        try:
            video = youtube.info(new.song_id)
        except Exception:
            video = None
        refused = "não consegui abrir o vídeo" if video is None else youtube.refuse(video)
        if refused:
            queue.remove(item["item"])
            raise HTTPException(422, refused)
        library.create(video | {"language": new.language, "state": "fila", "error": None, "lyrics": None, "art": None})
        jobs.add(new.song_id)
        return item

    @app.delete("/api/queue/{item}")
    def leave(request: Request, item: str):
        if not queue.remove(item, request.state.owner):
            raise HTTPException(404, "essa não é a sua música ou já saiu da fila")
