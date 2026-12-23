import logging
import time
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from karaoke import bridge, guest, lyrics, palco, tom, youtube
from karaoke.queue import Queue

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parents[1] / "web"
Language = Literal["pt", "en", "ja"]
MAX_ART = 3_000_000  # a tela já manda a imagem reduzida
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


class Favorite(BaseModel):
    favorita: bool


class Score(BaseModel):
    nome: str = Field(max_length=30, pattern=r"\S")
    nota: int = Field(ge=0, le=100)


class Word(BaseModel):
    text: str = Field(max_length=300)
    start: Seconds
    end: Seconds
    probability: float
    fill: list[Annotated[float, Field(ge=0, le=1)]] | None = Field(default=None, max_length=16)  # nota segurada: quanto já encheu


class Line(BaseModel):
    text: str = Field(max_length=300)
    start: Seconds
    end: Seconds
    words: list[Word] = Field(max_length=100)
    singers: list[Annotated[int, Field(ge=0, le=5)]] = Field(default=[], max_length=6)  # quem canta; vazio = todos
    ouvida: str | None = Field(default=None, max_length=350)  # ver timing.heard_key


class Timing(BaseModel):
    source: Literal["palavra", "linha", "espalhada", "ouvida"]
    offset: Seconds
    lines: list[Line] = Field(max_length=1000)


def create_app(library, jobs, queue, lan=None, key: str | None = None, tv_secret: str | None = None) -> FastAPI:
    tools = None
    if key:  # só na ponte, onde a biblioteca mora
        from karaoke import songs_mcp

        tools = songs_mcp.build(library, jobs)
        inner = songs_mcp.http_app(tools)
    app = FastAPI(lifespan=(lambda app: tools.session_manager.run()) if tools else None)
    invite = guest.Invite()
    tv_secret = key or tv_secret  # na ponte, a chave da TV sai da chave da casa
    guest.add_gate(app, library, lan, invite, key, tv_secret)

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
    if tools:
        app.add_middleware(songs_mcp.Door, inner=inner, token=songs_mcp.mcp_key(key))

    def song(id: str) -> dict:
        try:
            if meta := library.get(id):
                return meta
        except ValueError:
            pass
        raise HTTPException(404, "música não encontrada")

    @app.get("/api/search")
    def search(q: str):
        return lyrics.mark_timed(youtube.search(q))

    @app.get("/api/songs")
    def songs():
        # a letra crua do banco é o grosso da ficha e nenhuma tela usa
        return [{k: v for k, v in s.items() if k != "lyrics"} | library.usage(s["id"]) for s in library.list()]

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
        turns.drop_song(id)

    @app.post("/api/songs/{id}/retry")
    def retry(id: str):
        song(id)
        if not jobs.busy(id):
            jobs.add(id)

    @app.put("/api/songs/{id}/title")
    def rename(id: str, new: NewTitle):
        song(id)
        library.update(id, title=new.title.strip())

    @app.put("/api/songs/{id}/art")
    async def set_art(id: str, request: Request):
        song(id)
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_ART:
                raise HTTPException(413, "imagem grande demais")
        if not data.startswith(b"\xff\xd8\xff"):
            raise HTTPException(422, "não é uma imagem JPEG")
        (library.dir(id) / "capa.jpg").write_bytes(data)
        library.update(id, art=f"/api/songs/{id}/art?v={time.time_ns()}")  # endereço novo fura o cache

    @app.get("/api/songs/{id}/art")
    def get_art(id: str):
        song(id)
        path = library.dir(id) / "capa.jpg"
        if not path.exists():
            raise HTTPException(404, "sem capa própria")
        return FileResponse(path, media_type="image/jpeg", headers={
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=31536000"})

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
        library.drop_timing(id)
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
        library.write_timing(id, timing.model_dump(exclude_none=True))
        jobs.listen(id)
        return {"ouvindo": jobs.listening(id)}

    @app.get("/api/songs/{id}/timing/ouvindo")
    def listening(id: str):
        song(id)
        return {"ouvindo": jobs.listening(id)}

    @app.post("/api/songs/{id}/timing/voltar")
    def previous(id: str):
        song(id)
        if (jobs.busy(id) and not library.read_timing(id)) or not library.previous_timing(id):
            raise HTTPException(409, "não há versão anterior desta letra")

    @app.put("/api/songs/{id}/favorita")
    def favorite(id: str, new: Favorite):
        song(id)
        return library.set_usage(id, favorita=new.favorita)

    @app.get("/api/songs/{id}/notas")
    def scores(id: str):
        song(id)
        return library.scores(id)

    @app.post("/api/songs/{id}/notas")
    def add_score(id: str, new: Score):
        song(id)
        return library.add_score(id, new.nome.strip(), new.nota)

    @app.get("/api/songs/{id}/melody")
    def melody(id: str):
        song(id)
        path = library.dir(id) / "melody.json"
        if not path.exists():
            raise HTTPException(404, "melodia ainda não existe")
        return FileResponse(path, media_type="application/json")

    @app.get("/api/songs/{id}/audio/{track}")
    def audio(request: Request, id: str, track: Literal["instrumental", "lead", "backing", "tv", "apoio", "guia", "coro", "voz"],
              tom_: Annotated[int, Query(alias="tom", ge=-6, le=6)] = 0, vel: Annotated[int, Query(ge=70, le=120)] = 100):
        song(id)
        suffix, kind = ("flac", "audio/flac") if track in ("instrumental", "lead", "backing") else ("m4a", "audio/mp4")
        path = library.dir(id) / f"{track}.{suffix}"
        if not path.exists():
            raise HTTPException(404, "áudio ainda não existe")
        if (tom_ or vel != 100) and not request.state.owner:  # converter pesa: só a TV e o computador
            try:
                path, kind = tom.render(path, library.root.parent / "tons", tom_, vel), "audio/flac"
            except Exception as error:
                log.warning("tom de %s falhou: %s", id, getattr(error, "stderr", None) or error)
                raise HTTPException(503, "não consegui mudar o tom agora")
        # guarda por pouco tempo: a faixa só muda quando a música é refeita
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, max-age=600"})

    guest.add_routes(app, library, jobs, queue, lan, invite, tv_secret)
    turns = Queue(library.root.parent / "vez.json", "esperando a vez", hours=12)
    palco.add_routes(app, library, turns)
    if isinstance(jobs, bridge.Dispatch):
        bridge.add_worker_routes(app, library, jobs)

    if WEB.exists():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
