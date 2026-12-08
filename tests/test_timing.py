from karaoke.timing import best_fit, choose, shifted, windows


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


def lrc_at(*starts):
    return [{"text": "x", "start": s, "end": s + 3, "words": []} for s in starts]


VOICE = [(38.0, 41.0), (44.0, 47.0), (52.0, 55.0)]


def test_best_fit_prefers_lyrics_that_match_the_voice():
    stretched, right = lrc_at(14, 22, 33), lrc_at(23, 29, 37)
    index, shift = best_fit([stretched, right], VOICE)
    assert index == 1 and abs(shift - 15) < 0.2


def test_best_fit_without_voice_does_not_shift():
    assert best_fit([lrc_at(10)], []) == (0, 0.0)


def test_windows_are_ordered_and_never_negative():
    got = windows(shifted(lrc_at(0, 3, 40), -2.0))
    assert all(0 <= w["start"] < w["end"] for w in got)
    assert all(a["end"] <= b["start"] for a, b in zip(got, got[1:]))
