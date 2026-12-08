import pytest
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


def test_info_returns_what_the_server_needs(monkeypatch):
    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info",
                        lambda self, url, download=True: {"id": "a" * 11, "title": "T", "uploader": "U", "duration": 90, "x": 1})
    assert youtube.info("a" * 11) == {"id": "a" * 11, "title": "T", "channel": "U", "duration": 90}


@pytest.mark.parametrize("info", [{"duration": 901}, {"duration": None}, {"duration": 100, "is_live": True}])
def test_download_refuses_long_unknown_or_live(info):
    assert youtube.refuse(info)


def test_download_accepts_normal_song():
    assert youtube.refuse({"duration": 200}) is None
