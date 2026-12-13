import re
from pathlib import Path

BASE = {"quiet": True, "no_warnings": True, "noprogress": True}


LINK = re.compile(r"(?:https?://)?(?:www\.|m\.|music\.)?(?:youtu\.be/|youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/))([\w-]{11})(?![\w-])")


def video_id(text: str) -> str | None:
    match = LINK.match(text.strip())
    return match and match[1]


def search(query: str) -> list:
    import yt_dlp  # sob demanda: ~15 MB de RAM que a ponte só paga se alguém buscar

    if id := video_id(query):
        try:
            video = info(id)  # link colado: aquele vídeo, sem adivinhar
        except yt_dlp.utils.DownloadError:
            return []
        return [video] if video["duration"] else []
    with yt_dlp.YoutubeDL(BASE | {"extract_flat": True}) as ydl:
        data = ydl.extract_info(f"ytsearch5:{query}", download=False)
    return [
        {"id": e["id"], "title": e.get("title") or "", "channel": e.get("channel") or "", "duration": e["duration"]}
        for e in data["entries"]
        if e.get("duration")
    ]


MAX_SECONDS = 900


def url(id: str) -> str:
    return f"https://www.youtube.com/watch?v={id}"  # quem chama já validou o id


def info(id: str) -> dict:
    import yt_dlp

    with yt_dlp.YoutubeDL(BASE | {"noplaylist": True}) as ydl:
        data = ydl.extract_info(url(id), download=False)
    return {"id": id, "title": data.get("title") or "", "channel": data.get("channel") or data.get("uploader") or "",
            "duration": data.get("duration")}


def refuse(info: dict, **_):
    """match_filter do yt-dlp: texto recusa o download, None aceita."""
    if info.get("is_live") or not info.get("duration") or info["duration"] > MAX_SECONDS:
        return "vídeo ao vivo, sem duração ou com mais de 15 minutos"
    return None


def download(id: str, dest: Path) -> Path:
    import yt_dlp

    opts = BASE | {"format": "bestaudio/best", "noplaylist": True, "outtmpl": str(dest / "source.%(ext)s"),
                   "match_filter": refuse, "max_filesize": 200 * 1024 * 1024}
    with yt_dlp.YoutubeDL(opts) as ydl:
        data = ydl.extract_info(url(id), download=True)
        path = Path(ydl.prepare_filename(data))
    if not path.exists():
        raise ValueError(refuse(data) or "o download foi recusado (arquivo grande demais?)")
    return path
