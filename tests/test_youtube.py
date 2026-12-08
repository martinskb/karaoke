import yt_dlp
from karaoke import youtube


def test_search_returns_four_keys_and_skips_no_duration(monkeypatch):
    entries = [
        {"id": "a" * 11, "title": "T", "channel": "C", "duration": 100, "extra": 1},
        {"id": "b" * 11, "title": "Live", "channel": "C", "duration": None},
    ]
    seen = []
    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info",
                        lambda self, q, download=True: seen.append(q) or {"entries": entries})
    assert youtube.search("x") == [{"id": "a" * 11, "title": "T", "channel": "C", "duration": 100}]
    assert seen == ["ytsearch5:x"]
