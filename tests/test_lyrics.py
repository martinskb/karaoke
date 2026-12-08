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
