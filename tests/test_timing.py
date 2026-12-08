from karaoke.timing import choose


def line(text, start, p=0.9):
    return {"text": text, "start": start, "end": start + 1,
            "words": [{"text": text, "start": start, "end": start + 1, "probability": p}]}


LRC = [line("a", 10), line("b", 20), line("c", 30)]
T = ["a", "b", "c"]


def test_constant_intro_offset_is_fine():
    got = choose([line("a", 25), line("b", 35), line("c", 45)], LRC, T, [])
    assert got["source"] == "palavra" and got["lines"][0]["start"] == 25


def test_mostly_drifting_falls_back_to_lrc():
    assert choose([line("a", 10), line("b", 29), line("c", 52)], LRC, T, [])["source"] == "linha"


def test_one_lost_line_uses_lrc_time_shifted_by_intro():
    got = choose([line("a", 25), line("b", 26), line("c", 45)], LRC, T, [])
    assert got["source"] == "palavra"
    assert [(l["start"], bool(l["words"])) for l in got["lines"]] == [(25, True), (35, False), (45, True)]


def test_collapsed_line_is_replaced():
    collapsed = line("b", 20) | {"end": 20.0}
    got = choose([line("a", 10), collapsed, line("c", 30)], LRC, T, [])
    assert got["lines"][1]["words"] == [] and got["lines"][1]["end"] == 21


def test_low_confidence_pasted_is_spread_inside_voiced():
    got = choose([line(x, 0, 0.1) for x in T], None, T, [(5.0, 8.0), (20.0, 23.0)])
    assert got["source"] == "espalhada"
    assert [l["start"] for l in got["lines"]] == [5.0, 7.0, 21.0]


def test_no_voice_detected_still_returns_all_lines():
    assert len(choose(None, None, T, [])["lines"]) == 3
