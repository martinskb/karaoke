"""Leva para a ponte as músicas preparadas antes de ela existir. Nunca sobrescreve."""

from karaoke.worker import _send

FIELDS = ("id", "title", "channel", "duration", "language")


def send(client, library) -> tuple[int, int]:
    """Devolve (copiadas, que já estavam lá). Só leva o que está terminado."""
    copied = kept = 0
    for meta in library.list():
        if meta["state"] not in ("pronta", "sem_letra"):
            continue
        answer = client.post("/api/computador/importar", json={k: meta[k] for k in FIELDS})
        if answer.status_code == 409:
            kept += 1
            continue
        answer.raise_for_status()
        client.headers["X-Reserva"] = answer.json()["token"]
        _send(client, library, meta["id"], {})
        copied += 1
        print(f"  {meta['title']}")
    return copied, kept
