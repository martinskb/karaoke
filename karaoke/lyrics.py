import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import httpx

HEADERS = {"User-Agent": "karaoke-local/0.1"}


def clean_title(title: str) -> str:
    title = re.sub(r"[(\[{（【].*?[)\]}）】]", " ", title)
    title = re.sub(r"(?i)\b(official\s+)?(music|lyric)\s*(video|clip)\b|\bclipe\s+oficial\b|\bofficial\s+(video|audio|mv)\b", " ", title)
    title = re.sub(r'["“”「」『』]', " ", title)
    title = re.sub(r"(?i)\s(ft|feat)\.?\s.*$", " ", title)
    title = re.sub(r"\s[-–—|]\s", " ", title)
    return " ".join(title.split())


def search_query(title: str, channel: str) -> str:
    query = clean_title(title)
    artist = re.sub(r"(?i)(\s*-\s*topic|vevo|\s+(oficial|official)(\s+(youtube|channel))?)$", "", channel).strip()
    if re.search(r"\s[-–—|]\s", title) or any(a.lower() in query.lower() for a in artist.split(" / ")):
        return query
    return f"{artist} {query}"


def parse_lrc(lrc: str) -> list:
    marks = []
    for row in lrc.splitlines():
        if m := re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", row.strip()):
            marks.append((int(m[1]) * 60 + float(m[2]), m[3].strip()))
    marks.sort()
    ends = [t for t, _ in marks[1:]] + [marks[-1][0] + 5] if marks else []
    return [{"text": text, "start": t, "end": end, "words": []} for (t, text), end in zip(marks, ends) if text]


def search_lyrics(query: str, timeout: float = 20) -> list:
    r = httpx.get("https://lrclib.net/api/search", params={"q": query}, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return [
        {
            "synced": c.get("syncedLyrics"),
            "plain": c.get("plainLyrics") or "",
            "name": f'{c.get("artistName", "")} - {c.get("trackName", "")}',
            "duration": c.get("duration") or 0,
        }
        for c in r.json()
        if not c.get("instrumental") and (c.get("plainLyrics") or c.get("syncedLyrics"))
    ]


def close_matches(candidates: list, duration: float) -> list:
    close = [c for c in candidates if c["synced"] and abs(c["duration"] - duration) <= 3]
    return sorted(close, key=lambda c: abs(c["duration"] - duration))[:8]


def find_art(query: str):
    r = httpx.get("https://itunes.apple.com/search", params={"entity": "song", "limit": 5, "term": query},
                  headers=HEADERS, timeout=20)
    r.raise_for_status()
    for hit in r.json()["results"]:
        # capa de cover ou de homônimo é pior que a miniatura do vídeo
        if re.search(rf"(?i)(?<!\w){re.escape(hit['artistName'])}(?!\w)", query):
            return hit["artworkUrl100"].replace("100x100", "600x600")
    return None


def video_art(id: str) -> str:
    """Miniatura do vídeo na maior resolução que existir; nem todo vídeo tem as grandes."""
    base = f"https://i.ytimg.com/vi/{id}"
    for name in ("maxresdefault", "hq720", "sddefault"):
        try:
            if httpx.head(f"{base}/{name}.jpg", headers=HEADERS, timeout=10).status_code == 200:
                return f"{base}/{name}.jpg"
        except httpx.HTTPError:
            break
    return f"{base}/mqdefault.jpg"


@lru_cache(maxsize=512)
def _timed(query: str, duration: float) -> bool:
    return bool(close_matches(search_lyrics(query, timeout=6), duration))


def mark_timed(videos: list) -> list:
    """Cada resultado da busca ganha "timed": há letra com tempo e a mesma duração? (None: não deu para saber)"""
    def one(video):
        try:
            return video | {"timed": _timed(search_query(video["title"], video["channel"]), video["duration"])}
        except Exception:  # banco fora do ar não atrapalha a busca
            return video | {"timed": None}
    with ThreadPoolExecutor(5) as pool:
        return list(pool.map(one, videos))
