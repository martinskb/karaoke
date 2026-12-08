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
    ("GET", r"/celular\.(html|js|css)"),
    ("GET", r"/fonts/[\w-]+\.woff2"),
    ("GET", r"/api/(search|queue)"),
    ("POST", r"/api/queue"),
    ("DELETE", r"/api/queue/[\w-]+"),
]
DEVICE = re.compile(r"[\w-]{22}")
MAX_PREPARING = 10
SEARCHES_PER_MINUTE = 10


class NewEntry(BaseModel):
    song_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    name: str = Field(max_length=30, pattern=r"\S")
    language: Literal["pt", "en"] = "pt"


def is_host(request: Request) -> bool:
    try:  # só o IP da conexão; cabeçalhos como X-Forwarded-For não contam
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def add_gate(app: FastAPI, lan):
    searches = defaultdict(deque)

    def denied(message="leia o QR code de novo", status=403):
        return JSONResponse({"detail": message}, status_code=status)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        request.state.owner = None
        path = request.url.path
        if not is_host(request) and not (lan and path == "/entrar"):
            code = request.cookies.get("sessao", "")
            device = request.cookies.get("aparelho", "")
            if not lan or not secrets.compare_digest(code.encode(), lan["code"].encode()) or not DEVICE.fullmatch(device):
                return denied()
            if not any(request.method == m and re.fullmatch(p, path) for m, p in GUEST_ROUTES):
                return denied("só no computador do karaokê")
            request.state.owner = device
            if path == "/api/search":
                recent = searches[request.client.host]
                now = time.monotonic()
                while recent and now - recent[0] > 60:
                    recent.popleft()
                if len(recent) >= SEARCHES_PER_MINUTE:
                    return denied("muitas buscas; espere um minuto", 429)
                recent.append(now)
        return await call_next(request)


def add_routes(app: FastAPI, library, jobs, queue, lan, port: int = 8000):
    @app.get("/entrar")
    def enter(request: Request, c: str = ""):
        if not lan or not secrets.compare_digest(c.encode(), lan["code"].encode()):
            raise HTTPException(403, "leia o QR code de novo")
        device = request.cookies.get("aparelho", "")
        response = RedirectResponse("/celular.html", status_code=303)
        for key, value in (("sessao", lan["code"]),
                           ("aparelho", device if DEVICE.fullmatch(device) else secrets.token_urlsafe(16))):
            response.set_cookie(key, value, max_age=86400, httponly=True, samesite="strict")
        return response

    @app.get("/api/room")
    def room():
        if not lan:
            return None
        url = f"http://{lan['ip']}:{port}/entrar?c={lan['code']}"
        return {"url": url, "qr": segno.make(url).svg_data_uri(scale=5, border=2)}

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
