"""O computador: espelha a música da ponte, prepara com o Jobs de sempre e devolve."""
import logging
import os
import threading
import time

from karaoke.bridge import DONE, FILES, sha256

log = logging.getLogger(__name__)
BEAT = 5  # s
CHUNK = 1 << 20


def _blocks(path):
    with path.open("rb") as file:
        while block := file.read(CHUNK):
            yield block


def work_once(client, library, jobs) -> bool:
    response = client.post("/api/computador/pegar")
    if response.status_code == 204:
        return False
    response.raise_for_status()
    job = response.json()
    meta, theirs = job["meta"], job["files"]
    id = meta["id"]
    folder = library.dir(id)
    base = f"/api/computador/{id}"
    client.headers["X-Reserva"] = job["token"]

    # a ponte é a verdade: meta e sincronia são os dela
    library.create(meta)
    library.update(id, **{k: v for k, v in meta.items() if k != "id"})
    if "timing.json" not in theirs:
        (folder / "timing.json").unlink(missing_ok=True)
    for name, digest in theirs.items():
        path = folder / name
        if not path.exists() or sha256(path) != digest:
            part = folder / f"{name}.parte"  # cópia cortada nunca vira arquivo
            with client.stream("GET", f"{base}/arquivo/{name}") as got:
                got.raise_for_status()
                with part.open("wb") as file:
                    for chunk in got.iter_bytes(CHUNK):
                        file.write(chunk)
            os.replace(part, path)

    stop = threading.Event()

    def beat():
        while not stop.wait(BEAT):
            try:
                state = library.get(id)["state"]
                # música pronta também dá sinal (está ouvindo a voz, ou enviando): calado, a ponte o daria por desligado
                client.post(f"{base}/vivo", json={"state": "alinhando" if state in DONE else state})
            except Exception as error:  # sem rede por um instante
                log.warning("sinal de vida falhou: %s", error)

    client.post(f"{base}/vivo", json={"state": "fila"})
    heart = threading.Thread(target=beat, daemon=True)
    heart.start()
    try:  # o sinal segue até o envio terminar
        jobs.process(id)
        _send(client, library, id, theirs)
    finally:
        stop.set()
        heart.join()
    return True


def _send(client, library, id, theirs):
    folder, base = library.dir(id), f"/api/computador/{id}"
    for name in FILES:
        path = folder / name
        if not path.exists() or theirs.get(name) == sha256(path):
            continue
        url = f"{base}/arquivo/{name}"
        if client.head(url).headers.get("X-Sha256") == sha256(path):
            continue  # chegou numa tentativa anterior
        client.put(url, content=_blocks(path)).raise_for_status()
    done = library.get(id)
    result = client.post(f"{base}/pronto", json={k: done.get(k) for k in ("state", "error", "lyrics", "art")})
    if result.status_code != 410:  # apagada enquanto preparava: tudo bem
        result.raise_for_status()


def run(client, library, jobs, idle: float = 10):
    while True:
        try:
            if work_once(client, library, jobs):
                continue
        except Exception as error:  # ponte desligada ou rede caída: tenta de novo
            log.warning("sem trabalho por enquanto: %s", error)
        time.sleep(idle)
