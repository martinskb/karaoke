from karaoke import romaji


def timed(text, start=0.0, step=0.5):
    """Linha como o alinhador entrega em japonês: um pedaço por caractere."""
    words = [{"text": c, "start": start + i * step, "end": start + (i + 1) * step, "probability": 0.5}
             for i, c in enumerate(text)]
    return {"text": text, "start": start, "end": words[-1]["end"], "words": words}


def test_japanese_line_becomes_romaji_with_the_same_times():
    line = romaji.romanize_line(timed("君の名前は"))
    assert line["text"] == "Kimi no namae wa"
    assert "".join(w["text"] for w in line["words"]) == line["text"]
    assert [(w["start"], w["end"]) for w in line["words"]] == [(0.0, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 2.5)]


def test_line_without_japanese_is_untouched():
    line = timed("hey you")
    assert romaji.romanize_line(line) == line


def test_ready_romaji_takes_the_times_even_with_other_line_breaks():
    converted = [romaji.romanize_line(timed("君の名前を", 10.0)), romaji.romanize_line(timed("呼ぶよ", 20.0))]
    ready = [{"text": "Kimi no", "start": 1.0, "end": 2.0},
             {"text": "namae o yobu yo", "start": 2.0, "end": 12.0}]  # "o" em vez de "wo"
    lines = romaji.transfer(converted, ready)
    assert [l["text"] for l in lines] == ["Kimi no", "namae o yobu yo"]
    assert (lines[0]["start"], lines[0]["end"]) == (10.0, 11.0)
    assert lines[1]["start"] == 11.0 and lines[1]["end"] == 21.5
    assert [w["text"] for w in lines[1]["words"]] == ["namae", " o", " yobu", " yo"]
    assert lines[1]["words"][2]["start"] == 20.0


def test_ready_romaji_of_another_song_is_refused():
    converted = [romaji.romanize_line(timed("君の名前を呼ぶよ"))]
    assert romaji.transfer(converted, [{"text": "Taigi meibun ni shibirekirashita", "start": 0, "end": 5}]) is None


def test_untimed_text_line_that_was_not_heard_sits_between_its_neighbours():
    heard = [{"text": "um dois", "start": 10.0, "end": 12.0, "words": []},
             {"text": "tres quatro", "start": 20.0, "end": 22.0, "words": []}]
    pasted = [{"text": t, "start": 0.0, "end": 0.0} for t in ("um dois", "xyz", "tres quatro")]
    lines = romaji.transfer(heard, pasted)
    assert [(l["start"], l["end"]) for l in lines] == [(10.0, 12.0), (12.0, 20.0), (20.0, 22.0)]
    assert lines[1]["words"] == []
