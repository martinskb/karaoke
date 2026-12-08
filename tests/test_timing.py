from karaoke.timing import choose


def line(text, start, p=0.9):
    return {"text": text, "start": start, "end": start + 1,
            "words": [{"text": text, "start": start, "end": start + 1, "probability": p}]}


LRC = [line("a", 10), line("b", 20), line("c", 30)]
T = ["a", "b", "c"]


def test_constant_intro_offset_is_fine():
    got = choose([line("a", 25), line("b", 35), line("c", 45)], LRC, T, [])
    assert got["source"] == "palavra" and got["lines"][0]["start"] == 25


def test_drift_falls_back_to_lrc():
    assert choose([line("a", 10), line("b", 29), line("c", 30)], LRC, T, [])["source"] == "linha"


def test_low_confidence_pasted_is_spread_inside_voiced():
    got = choose([line(x, 0, 0.1) for x in T], None, T, [(5.0, 8.0), (20.0, 23.0)])
    assert got["source"] == "espalhada"
    assert [l["start"] for l in got["lines"]] == [5.0, 7.0, 21.0]


def test_no_voice_detected_still_returns_all_lines():
    assert len(choose(None, None, T, [])["lines"]) == 3
