from pathlib import Path

import yt_dlp

BASE = {"quiet": True, "no_warnings": True, "noprogress": True}


def search(query: str) -> list:
    with yt_dlp.YoutubeDL(BASE | {"extract_flat": True}) as ydl:
        info = ydl.extract_info(f"ytsearch5:{query}", download=False)
    return [
        {"id": e["id"], "title": e.get("title") or "", "channel": e.get("channel") or "", "duration": e["duration"]}
        for e in info["entries"]
        if e.get("duration")
    ]


def download(id: str, dest: Path) -> Path:
    opts = BASE | {"format": "bestaudio/best", "noplaylist": True, "outtmpl": str(dest / "source.%(ext)s")}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={id}", download=True)
        return Path(ydl.prepare_filename(info))
