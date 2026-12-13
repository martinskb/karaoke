import httpx
from karaoke import lyrics
from karaoke.lyrics import clean_title, close_matches, parse_lrc, search_query


def test_clean_title():
    assert clean_title("Charlie Brown Jr. - Lugar ao Sol (Clipe Oficial) [HD]") == "Charlie Brown Jr. Lugar ao Sol"
    assert clean_title("Artist - Song ft. Someone (Official Video)") == "Artist Song"


def test_parse_lrc():
    lines = parse_lrc("[00:01.50]um\n[00:03.00]\n[00:10.00]dois")
    assert [(l["text"], l["start"], l["end"]) for l in lines] == [("um", 1.5, 3.0), ("dois", 10.0, 15.0)]


def test_close_matches_respects_duration_closest_first():
    c = [{"synced": "x", "duration": 183}, {"synced": "y", "duration": 181}, {"synced": None, "duration": 180},
         {"synced": "z", "duration": 200}]
    assert [m["synced"] for m in close_matches(c, 180)] == ["y", "x"]
    assert close_matches(c, 100) == []


def test_search_query_adds_artist_from_channel_only_when_title_lacks_it():
    assert search_query("Lugar Ao Sol", "Charlie Brown Jr. - Topic") == "Charlie Brown Jr. Lugar Ao Sol"
    assert search_query("Charlie Brown Jr - Lugar ao Sol", "Radar Records Oficial") == "Charlie Brown Jr Lugar ao Sol"
    assert search_query("Adele Hello", "AdeleVEVO") == "Adele Hello"


def test_video_jargon_does_not_reach_the_lyrics_search():
    title = 'LiSA "ADAMAS" MUSiC CLiP ("Sword Art Online: Alicization" Opening Theme Song)'
    assert lyrics.search_query(title, "LiSA Official YouTube") == "LiSA ADAMAS"
    assert lyrics.search_query("YOASOBI「アイドル」Official Music Video", "Ayase / YOASOBI") == "YOASOBI アイドル"
    assert lyrics.clean_title("Banda - Clipe Oficial Da Vida") == "Banda Da Vida"


def test_cover_art_only_when_the_artist_is_the_one_asked_for(monkeypatch):
    class Reply:
        def raise_for_status(self): pass
        def json(self): return {"results": [{"artistName": "Mr Dooves", "artworkUrl100": "http://a/100x100.jpg"}]}

    monkeypatch.setattr(lyrics.httpx, "get", lambda *a, **k: Reply())
    assert lyrics.find_art("Beyblade Metal Fusion Opening") is None
    assert lyrics.find_art("mr dooves Beyblade") == "http://a/600x600.jpg"


def test_video_thumbnail_is_the_largest_that_exists(monkeypatch):
    monkeypatch.setattr(lyrics.httpx, "head", lambda url, **k: httpx.Response(200 if "hq720" in url else 404))
    assert lyrics.video_art("abc") == "https://i.ytimg.com/vi/abc/hq720.jpg"
    monkeypatch.setattr(lyrics.httpx, "head", lambda url, **k: (_ for _ in ()).throw(httpx.ConnectError("off")))
    assert lyrics.video_art("abc") == "https://i.ytimg.com/vi/abc/mqdefault.jpg"


def test_search_results_say_if_a_timed_lyric_of_the_same_length_exists(monkeypatch):
    lyrics._timed.cache_clear()
    banco = {"Maroon 5 Sugar": [{"synced": "[00:01.00]a", "plain": "a", "name": "x", "duration": 235}]}
    def busca(query, timeout=20):
        if query == "boom":
            raise httpx.ConnectError("off")
        return banco.get(query, [])
    monkeypatch.setattr(lyrics, "search_lyrics", busca)
    videos = [{"title": "Maroon 5 - Sugar", "channel": "x", "duration": 236},   # mesma duração
              {"title": "Maroon 5 - Sugar", "channel": "x", "duration": 264},   # versão mais longa
              {"title": "boom", "channel": "boom", "duration": 100}]
    assert [v["timed"] for v in lyrics.mark_timed(videos)] == [True, False, None]
