"""No computador: serve as páginas em localhost (o microfone exige) e repassa a API à ponte."""
import posixpath
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

WEB = Path(__file__).resolve().parents[1] / "web"
SEND = ("content-type", "range")
KEEP = ("content-type", "content-length", "content-range", "accept-ranges", "cache-control")


def create_proxy(bridge_url: str, key: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    app = FastAPI()
    bridge = httpx.AsyncClient(base_url=bridge_url, transport=transport, timeout=60,
                               headers={"Authorization": f"Bearer {key}"})

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "origem recusada"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def forward(path: str, request: Request):
        # o httpx resolve "." e "..": confere o caminho já resolvido
        clean = posixpath.normpath(f"/api/{path}")
        if ".." in path or not clean.startswith("/api/") or clean.startswith("/api/computador"):
            return JSONResponse({"detail": "não existe"}, status_code=404)
        forwarded = bridge.build_request(
            request.method, f"/api/{path}", params=request.query_params, content=await request.body(),
            headers={k: request.headers[k] for k in SEND if k in request.headers})
        try:
            answer = await bridge.send(forwarded, stream=True)
        except httpx.TransportError:
            return JSONResponse({"detail": "Sem conexão com o karaokê."}, status_code=502)
        return StreamingResponse(answer.aiter_bytes(), status_code=answer.status_code,
                                 headers={k: answer.headers[k] for k in KEEP if k in answer.headers},
                                 background=BackgroundTask(answer.aclose))

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
