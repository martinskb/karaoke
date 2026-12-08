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


@pytest.mark.parametrize("link", [
    "https://www.youtube.com/watch?v=bx1Bh8ZvH84&list=abc",
    "https://youtu.be/bx1Bh8ZvH84?si=x",
    "youtube.com/shorts/bx1Bh8ZvH84",
])
def test_pasted_link_returns_that_exact_video(monkeypatch, link):
    video = {"id": "bx1Bh8ZvH84", "title": "t", "channel": "c", "duration": 10}
    monkeypatch.setattr(youtube, "info", lambda id: video if id == "bx1Bh8ZvH84" else None)
    assert youtube.search(link) == [video]


def test_link_from_another_site_is_not_treated_as_a_video():
    assert youtube.video_id("https://evil.example/watch?v=bx1Bh8ZvH84") is None
    assert youtube.video_id("wonderwall oasis") is None
