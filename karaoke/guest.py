"""Porteiro do modo rede e rotas da fila: anfitrião (PC ou chave), TV (chave própria) e convidado."""
import hmac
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
    ("GET", r"/(celular\.(html|js|css)|icone\.svg|icone-180\.png|manifest\.webmanifest|palette\.js|title\.js)"),
    ("GET", r"/fonts/[\w-]+\.woff2"),
    ("GET", r"/api/(search|queue|status)"),
    ("GET", r"/api/songs/[\w-]{11}/art"),
    ("POST", r"/api/queue"),
    ("DELETE", r"/api/queue/[\w-]+"),
]
# corrigir letra pelo celular: só das músicas que o próprio aparelho trouxe
EDIT_ROUTES = [
    ("GET", r"/(editor\.(js|css)|singers\.js)"),
    ("GET", r"/api/editaveis"),
    ("GET", r"/api/songs/[\w-]{11}/(timing|audio/guia)"),
    ("PUT", r"/api/songs/[\w-]{11}/timing"),
]
# a TV vê, toca e pula; não mexe na biblioteca
TV_ROUTES = [
    ("GET", r"/(tv(-visuais)?\.(html|js|css)|sync\.js|singers\.js|toast\.(js|css)|icone\.svg|palette\.js|title\.js|lane\.js|score\.js)"),
    ("GET", r"/fonts/[\w-]+\.woff2"),
    ("GET", r"/api/(songs|queue|status|room)"),
    ("GET", r"/api/songs/[\w-]{11}/(timing|melody|art|audio/(tv|apoio|guia))"),
    ("POST", r"/api/room"),
    ("DELETE", r"/api/queue/[\w-]+"),
]
SCREEN = re.compile(r"[a-z0-9-]{1,12}")  # nome da tela; vazio é o computador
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


def tv_key(key: str) -> str:
    """Sai da chave da casa, mas não dá para voltar dela para a chave."""
    return hmac.new(key.encode(), b"tv", "sha256").hexdigest()


def is_tv(text: str, key: str | None) -> bool:
    return bool(key) and secrets.compare_digest(text.encode(), tv_key(key).encode())


def brought_by(library, id: str) -> str:
    """Aparelho que trouxe a música. Fica num arquivo à parte: a ficha vai para a TV e o computador."""
    try:
        return (library.dir(id) / "dono").read_text()
    except OSError:
        return ""


def add_gate(app: FastAPI, library, lan, invite: Invite, key: str | None = None, tv_secret: str | None = None):
    searches = defaultdict(deque)

    def denied(message="leia o QR code de novo", status=403):
        return JSONResponse({"detail": message}, status_code=status)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        request.state.owner, request.state.tv = None, False
        path, screen = request.url.path, request.query_params.get("tela", "")

        def listed(routes):
            return any(request.method == m and re.fullmatch(p, path) for m, p in routes)

        if not is_host(request, key) and not (lan and path in ("/entrar", "/entrar-tv")):
            if is_tv(request.cookies.get("tv", ""), tv_secret) and listed(TV_ROUTES):
                request.state.tv = True
            else:
                if not lan or not invite.matches(request.cookies.get("sessao", "")):
                    return denied()
                song = re.match(r"/api/songs/([\w-]{11})/", path)
                own = not song or brought_by(library, song[1]) == request.client.host
                if not listed(GUEST_ROUTES) and not (listed(EDIT_ROUTES) and own):
                    return denied("só no computador do karaokê")
                # o convidado é o aparelho na rede: cookie dá para inventar, o IP não
                request.state.owner = request.client.host
                screen = request.cookies.get("tela", "")  # a do QR que ele leu
                if path == "/api/search" and not allow(searches[request.client.host], SEARCHES_PER_MINUTE, 60):
                    return denied("muitas buscas; espere um minuto", 429)
        request.state.screen = screen if SCREEN.fullmatch(screen) else ""
        return await call_next(request)


def add_routes(app: FastAPI, library, jobs, queue, lan, invite: Invite, tv_secret: str | None = None):
    new_songs = defaultdict(deque)

    @app.get("/api/status")
    def status(request: Request):
        # sem ponte, quem responde é o próprio computador
        on = jobs.online() if hasattr(jobs, "online") else True
        if request.state.owner:
            extra = {"screen": request.state.screen} if request.state.screen else {}
            return {"computer": on} | extra
        return {"computer": on, "you": request.client.host}

    @app.get("/entrar")
    def enter(request: Request, c: str = ""):
        if not lan or not invite.matches(c):
            raise HTTPException(403, "leia o QR code de novo")
        response = RedirectResponse("/celular.html", status_code=303)
        # "lax", não "strict": o link vem da câmera, e o strict não segue no redirecionamento
        response.set_cookie("sessao", c, max_age=Invite.HOURS * 3600, httponly=True, samesite="lax")
        if request.state.screen:
            response.set_cookie("tela", request.state.screen, max_age=Invite.HOURS * 3600, samesite="lax")
        else:
            response.delete_cookie("tela")
        return response

    @app.get("/entrar-tv")
    def enter_tv(request: Request, k: str = ""):
        if not is_tv(k, tv_secret):
            raise HTTPException(403, "chave da TV errada")
        response = RedirectResponse(f"/tv.html?tela={request.state.screen}", status_code=303)
        response.set_cookie("tv", k, max_age=400 * 86400, httponly=True, samesite="strict")
        return response

    @app.get("/api/room")
    def room(request: Request):
        if not lan:
            return None
        if not invite.code():
            return {"open": False, "off": invite.off}
        url = f"http://{lan['ip']}:{lan['port']}/entrar?c={invite.code()}"
        if request.state.screen:
            url += f"&tela={request.state.screen}"
        return {"open": True, "url": url, "until": invite.until,
                "qr": segno.make(url).svg_data_uri(scale=5, border=2)}

    @app.post("/api/room")
    def open_room(request: Request):
        # a TV só acende um QR vencido: não troca o que está valendo nem religa o desligado
        if lan and not (request.state.tv and (invite.code() or invite.off)):
            invite.open()
        return room(request)

    @app.get("/api/editaveis")
    def editable(request: Request):
        # só id e nome: o resto da ficha da música não é para convidado
        return [{"id": s["id"], "title": s["title"]} for s in library.list()
                if s["state"] == "pronta" and brought_by(library, s["id"]) == request.state.owner]

    @app.delete("/api/room")
    def close_room(request: Request):
        invite.close()
        return room(request)

    def forget_ready():  # o que terminou de baixar sai da lista sozinho
        for song_id in queue.songs():
            if (library.get(song_id) or {}).get("state") == "pronta":
                queue.drop_song(song_id)

    @app.get("/api/queue")
    def view(request: Request):
        forget_ready()
        entries = []
        for entry in queue.view(request.state.owner, request.state.screen):
            if song := library.get(entry["song_id"]):
                entries.append(entry | {k: song.get(k) for k in ("title", "state", "art")})
        return entries

    @app.post("/api/queue")
    def enqueue(request: Request, new: NewEntry):
        owner = request.state.owner
        known = library.get(new.song_id)
        if known and known["state"] == "pronta":
            return {"item": None, "song_id": new.song_id, "name": new.name.strip()}
        forget_ready()
        if owner and not known and jobs.pending() >= MAX_PREPARING:
            raise HTTPException(429, "muitas músicas preparando; espere um pouco")
        try:  # a vaga é reservada antes de baixar qualquer coisa
            item = queue.add(new.song_id, new.name.strip(), owner, request.state.screen)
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
        if owner:
            (library.dir(new.song_id) / "dono").write_text(owner)
        jobs.add(new.song_id)
        return item

    @app.delete("/api/queue/{item}")
    def leave(request: Request, item: str):
        if not queue.remove(item, request.state.owner, request.state.screen if request.state.tv else None):
            raise HTTPException(404, "essa não é a sua música ou ela já saiu da lista")
