"""Leva para a ponte as músicas preparadas antes de ela existir. Nunca sobrescreve."""

from karaoke.worker import _send

FIELDS = ("id", "title", "channel", "duration", "language")


def send(client, library) -> tuple[int, int, list]:
    """Devolve (copiadas, que já estavam lá, [(título, motivo)] das que ficaram). Só leva o que está terminado."""
    copied, kept, left = 0, 0, []
    for meta in library.list():
        if meta["state"] not in ("pronta", "sem_letra"):
            continue
        answer = client.post("/api/computador/importar", json={k: meta[k] for k in FIELDS})
        if answer.status_code == 409 and answer.json()["detail"] == "essa já está aqui":
            kept += 1
        elif answer.status_code == 409:
            left.append((meta["title"], "a ponte está mexendo nela; rode de novo em alguns minutos"))
        elif answer.status_code == 422:
            left.append((meta["title"], "dados que a ponte não aceita (duração, nome ou idioma)"))
        else:
            answer.raise_for_status()
            client.headers["X-Reserva"] = answer.json()["token"]
            _send(client, library, meta["id"], {})
            copied += 1
            print(f"  {meta['title']}")
    return copied, kept, left
