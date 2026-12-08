from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from karaoke import bridge, guest, lyrics, youtube

WEB = Path(__file__).resolve().parents[1] / "web"
Language = Literal["pt", "en", "ja"]
Seconds = float


class NewSong(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    title: str = Field(max_length=300)
    channel: str = Field(max_length=300)
    duration: Seconds = Field(gt=0, le=900)
    language: Language


class NewLyrics(BaseModel):
    synced: str | None = Field(default=None, max_length=50_000)
    plain: str = Field(max_length=50_000)
    name: str = Field(max_length=300)
    language: Language


class NewTitle(BaseModel):
    title: str = Field(max_length=300, pattern=r"\S")


class Word(BaseModel):
    text: str
    start: Seconds
    end: Seconds
    probability: float


class Line(BaseModel):
    text: str
    start: Seconds
    end: Seconds
    words: list[Word]


class Timing(BaseModel):
    source: Literal["palavra", "linha", "espalhada", "ouvida"]
    offset: Seconds
    lines: list[Line]


def create_app(library, jobs, queue, lan=None, key: str | None = None, tv_secret: str | None = None) -> FastAPI:
    app = FastAPI()
    invite = guest.Invite()
    tv_secret = key or tv_secret  # na ponte, a chave da TV sai da chave da casa
    guest.add_gate(app, lan, invite, key, tv_secret)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "origem recusada"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    hosts = ["127.0.0.1", "localhost", *([lan["ip"]] if lan else [])]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    def song(id: str) -> dict:
        try:
            if meta := library.get(id):
                return meta
        except ValueError:
            pass
        raise HTTPException(404, "música não encontrada")

    @app.get("/api/search")
    def search(q: str):
        return youtube.search(q)

    @app.get("/api/songs")
    def songs():
        return library.list()

    @app.post("/api/songs")
    def add(new: NewSong):
        if found := library.get(new.id):
            return found
        meta = library.create(new.model_dump() | {"state": "fila", "error": None, "lyrics": None, "art": None})
        jobs.add(new.id)
        return meta

    @app.delete("/api/songs/{id}")
    def delete(id: str):
        song(id)
        if jobs.busy(id):
            raise HTTPException(409, "ainda processando")
        library.delete(id)
        queue.drop_song(id)

    @app.post("/api/songs/{id}/retry")
    def retry(id: str):
        song(id)
        if not jobs.busy(id):
            jobs.add(id)

    @app.put("/api/songs/{id}/title")
    def rename(id: str, new: NewTitle):
        song(id)
        library.update(id, title=new.title.strip())

    @app.get("/api/songs/{id}/lyrics")
    def find_lyrics(id: str, q: str = ""):
        meta = song(id)
        return lyrics.search_lyrics(q or lyrics.search_query(meta["title"], meta["channel"]))

    @app.put("/api/songs/{id}/lyrics")
    def set_lyrics(id: str, new: NewLyrics):
        song(id)
        if not new.plain.strip() and not lyrics.parse_lrc(new.synced or ""):
            raise HTTPException(422, "letra vazia")
        if jobs.busy(id):
            raise HTTPException(409, "ainda processando")
        library.update(id, lyrics=new.model_dump(exclude={"language"}), language=new.language)
        (library.dir(id) / "timing.json").unlink(missing_ok=True)
        jobs.add(id)

    @app.get("/api/songs/{id}/timing")
    def get_timing(id: str):
        song(id)
        if timing := library.read_timing(id):
            return timing
        raise HTTPException(404, "sem sincronia")

    @app.put("/api/songs/{id}/timing")
    def set_timing(id: str, timing: Timing):
        song(id)
        library.write_timing(id, timing.model_dump())

    @app.get("/api/songs/{id}/melody")
    def melody(id: str):
        song(id)
        path = library.dir(id) / "melody.json"
        if not path.exists():
            raise HTTPException(404, "melodia ainda não existe")
        return FileResponse(path, media_type="application/json")

    @app.get("/api/songs/{id}/audio/{track}")
    def audio(id: str, track: Literal["instrumental", "lead", "backing", "tv", "guia"]):
        song(id)
        suffix, kind = ("m4a", "audio/mp4") if track in ("tv", "guia") else ("flac", "audio/flac")
        path = library.dir(id) / f"{track}.{suffix}"
        if not path.exists():
            raise HTTPException(404, "áudio ainda não existe")
        # a faixa de uma música não muda: o navegador guarda e não baixa de novo
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, max-age=604800"})

    guest.add_routes(app, library, jobs, queue, lan, invite, tv_secret)
    if isinstance(jobs, bridge.Dispatch):
        bridge.add_worker_routes(app, library, jobs)

    if WEB.exists():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
