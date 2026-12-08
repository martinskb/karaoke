from karaoke.lyrics import clean_title, parse_lrc, pick, search_query


def test_clean_title():
    assert clean_title("Charlie Brown Jr. - Lugar ao Sol (Clipe Oficial) [HD]") == "Charlie Brown Jr. Lugar ao Sol"
    assert clean_title("Artist - Song ft. Someone (Official Video)") == "Artist Song"


def test_parse_lrc():
    lines = parse_lrc("[00:01.50]um\n[00:03.00]\n[00:10.00]dois")
    assert [(l["text"], l["start"], l["end"]) for l in lines] == [("um", 1.5, 3.0), ("dois", 10.0, 15.0)]


def test_pick_respects_duration():
    c = [{"synced": "x", "duration": 200}, {"synced": "y", "duration": 182}, {"synced": None, "duration": 180}]
    assert pick(c, 180)["synced"] == "y"
    assert pick(c, 100) is None


def test_search_query_adds_artist_from_channel_only_when_title_lacks_it():
    assert search_query("Lugar Ao Sol", "Charlie Brown Jr. - Topic") == "Charlie Brown Jr. Lugar Ao Sol"
    assert search_query("Charlie Brown Jr - Lugar ao Sol", "Radar Records Oficial") == "Charlie Brown Jr Lugar ao Sol"
    assert search_query("Adele Hello", "AdeleVEVO") == "Adele Hello"
