from karaoke import timing
from karaoke.timing import anchor_shift, holes, speech_end, with_speech
from karaoke.timing import pick_language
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


def _line(*spans):
    words = [{"text": f"w{i}", "start": a, "end": b, "probability": 0.5} for i, (a, b) in enumerate(spans)]
    return {"text": "x", "start": spans[0][0], "end": spans[-1][1], "words": words}


def test_squashed_line_is_aligned_again():
    healthy, broken = _line((0.0, 1.0), (1.0, 2.0)), _line((3.0, 5.0), (5.0, 5.0), (5.0, 5.0))
    better = _line((3.0, 4.0), (4.0, 5.0), (5.0, 7.0))["words"]
    asked = []
    lines = timing.repair([healthy, broken], lambda i: asked.append(i) or better, [])
    assert asked == [1]
    assert lines[0] == healthy
    assert (lines[1]["words"], lines[1]["start"], lines[1]["end"]) == (better, 3.0, 7.0)


def test_retry_that_is_not_better_is_ignored():
    broken = _line((3.0, 5.0), (5.0, 5.0), (5.0, 5.0))
    worse = _line((3.0, 3.0), (3.0, 3.0), (3.0, 5.0))["words"]
    assert timing.repair([broken], lambda i: worse, []) == [broken]
    assert timing.repair([broken], lambda i: [], []) == [broken]


def test_word_does_not_fill_during_a_breath():
    line = _line((36.0, 38.9), (38.9, 41.0), (41.0, 42.0))
    fixed = timing.repair([line], lambda i: [], [[30.0, 40.1], [40.8, 45.0]])[0]["words"]
    assert [(w["start"], w["end"]) for w in fixed] == [(36.0, 38.9), (40.8, 41.0), (41.0, 42.0)]


def test_window_follows_the_voice_past_an_early_end_mark():
    lrc = [{"text": "a", "start": 37.12, "end": 41.07}, {"text": "b", "start": 45.12, "end": 47.0}]
    voiced = [[26.55, 40.1], [40.85, 45.05], [46.6, 55.0]]
    assert timing.windows(lrc, voiced)[0]["end"] == 44.85
    assert timing.windows(lrc, [[36.0, 40.0]])[0]["end"] == 40.87  # solo depois: fica a marca


def test_words_heard_where_nobody_sings_are_dropped():
    lines = [_line((1.0, 2.0)), _line((50.0, 51.0))]
    assert timing.sung(lines, [[0.0, 10.0]]) == lines[:1]


def test_clear_voice_language_beats_the_default_button():
    assert pick_language({"en": 0.93, "pt": 0.02}, "pt") == "en"
    assert pick_language({"en": 0.4, "pt": 0.3}, "pt") == "pt"  # na dúvida, vale a escolha
    assert pick_language({"ru": 0.9, "en": 0.05}, "pt") == "pt"  # só as três que o app trata


def heard(*pairs):
    return [{"text": f" {t}", "start": float(s), "end": s + 0.4} for t, s in pairs]


def test_finds_where_the_sung_phrase_starts_after_a_spoken_intro():
    words = heard(("Essa", 7), ("é", 8), ("uma", 9), ("história.", 10), ("Mandei", 25), ("meu", 26), ("cadiláquio", 27))
    assert speech_end(words, "Mandei meu Cadillac pro mecânico outro dia") == 4
    assert speech_end(words, "Parei na contramão sem perceber") is None


def test_speech_goes_before_the_phrase_it_was_swallowing():
    timing = {"source": "palavra", "offset": 0.0, "lines": [{"text": "A", "start": 7}, {"text": "B", "start": 27}]}
    found = [{"index": 0, "speech": [{"text": "fala", "start": 7}], "line": {"text": "A", "start": 25}}]
    assert [l["text"] for l in with_speech(timing, found)["lines"]] == ["fala", "A", "B"]
    assert with_speech(timing | {"source": "linha"}, found)["lines"] == timing["lines"]


def test_finds_sung_stretches_the_transcription_skipped():
    lines = [{"start": 10.0, "end": 14.0}, {"start": 20.0, "end": 22.0}]
    voiced = [[10, 19], [20, 22.5], [30, 33]]
    assert holes(lines, voiced) == [(14.0, 19), (30, 33)]
    assert holes([], []) == []


def test_shift_comes_from_where_the_words_are_heard():
    lrc = [{"text": "I'm hurtin' baby", "start": 8.4}, {"text": "I'm broken down", "start": 10.5},
           {"text": "I need your lovin', lovin', I need it now", "start": 12.5}, {"text": "Hey", "start": 25.0}]
    heard = [{"text": " I'm hurting baby,", "start": 7.6}, {"text": " I'm broken down.", "start": 10.6},
             {"text": " I need you loving, loving, I need it now.", "start": 12.2}, {"text": " Hey.", "start": 40.0}]
    assert anchor_shift(heard, lrc) == -0.3  # a mediana; "Hey" é curto demais para valer
    assert anchor_shift(heard[:1], lrc) is None  # uma só não basta
    assert anchor_shift([{"text": "outra coisa qualquer", "start": 9.0}] * 3, lrc) is None


def test_tidy_line_without_words_follows_the_voice_not_the_pause():
    lrc = [{"text": "um dois três", "start": 10.0, "end": 20.0, "words": []},
           {"text": "quatro", "start": 20.0, "end": 25.0, "words": []}]
    got = timing.tidy(lrc, [(10.1, 12.1), (20.0, 21.0)])
    first = got[0]
    assert [w["text"] for w in first["words"]] == ["um", " dois", " três"]
    assert first["start"] == 10.1 and first["end"] == 12.1  # a pausa até 20 s não conta
    assert first["words"][0]["end"] <= first["words"][1]["start"] + 1e-9
    assert timing.tidy(lrc, []) == lrc  # sem voz medida, fica como veio
    keep = [line("a", 10)]
    assert timing.tidy(keep, [(10.0, 11.0)]) == keep  # quem já tem palavras não muda


def test_tidy_shrinks_words_over_silence_and_squashed_lines_follow_the_voice():
    stretched = {"text": "a b", "start": 10.0, "end": 16.0, "words": [
        {"text": "a", "start": 10.0, "end": 10.5, "probability": 1},
        {"text": " b", "start": 10.5, "end": 16.0, "probability": 1}]}  # "b" atravessa 4 s de silêncio
    got = timing.tidy([stretched], [(10.0, 11.0), (15.5, 16.0)])[0]["words"]
    assert got[1]["end"] <= 16.0 and got[1]["start"] >= got[0]["end"]
    assert got[1]["end"] - got[1]["start"] < 1.6
    crushed = {"text": "x y z", "start": 30.0, "end": 30.0, "words": [
        {"text": w, "start": 30.0, "end": 30.0, "probability": 1} for w in ("x", " y", " z")]}
    nxt = {"text": "fim", "start": 34.0, "end": 36.0, "words": []}
    done = timing.tidy([crushed, nxt], [(30.0, 33.0)])[0]
    assert done["words"][0]["end"] > done["words"][0]["start"] and done["end"] == 33.0


def test_backing_vocals_in_parentheses_leave_the_lines():
    lines = [{"text": "main", "start": 1.0, "end": 3.0, "words": []}, {"text": "(oh yeah)", "start": 2.5, "end": 3.0, "words": []},
             {"text": "next", "start": 4.0, "end": 5.0, "words": []}]
    assert [l["text"] for l in timing.without_backing(lines)] == ["main", "next"]
    allp = [{"text": "(a)", "start": 1.0, "end": 2.0, "words": []}, {"text": "(b)", "start": 2.0, "end": 3.0, "words": []}]
    assert timing.without_backing(allp) == allp  # letra toda entre parênteses não some


def test_heard_times_only_enter_when_they_make_sense():
    line = {"text": "mundo de sol", "start": 10, "end": 13, "singers": [1], "words": []}
    key = timing.heard_key(line)

    def word(start, end, probability=0.8, fill=None):
        return {"start": start, "end": end, "probability": probability, "fill": fill}

    good = [word(10.1, 11, fill=[0.8]), word(11, 11.4), word(11.5, 13)]
    done = timing.apply_heard([line], {key: good})[0]
    assert (done["start"], done["end"], done["singers"]) == (10.1, 13, [1])
    assert [w["text"] for w in done["words"]] == ["mundo", " de", " sol"] and done["words"][0]["fill"] == [0.8] and "fill" not in done["words"][1]
    assert not timing.unheard({"lines": [done]}) and timing.unheard({"lines": [done | {"text": "outro"}]})
    for bad in ([], good[:2], [word(10, 11), word(10.5, 12), word(12, 13)], [word(10, 10.5), word(10.5, 10.8), word(10.8, 11)],
                [w | {"probability": 0.05} for w in good]):
        kept = timing.apply_heard([line], {key: bad})[0]
        assert kept["words"] == [] and not timing.unheard({"lines": [kept]})  # fica como estava e não volta para a fila
    assert timing.apply_heard([line], {"outra": good}) == [line]


def test_heard_line_ends_where_the_next_begins():
    def line(text, start, end):
        return {"text": text, "start": start, "end": end, "words": [{"text": text, "start": start, "end": end}]}
    first, second = line("jornada", 1.0, 2.0), line("emoções", 2.0, 3.0)
    found = {timing.heard_key(first): [{"start": 1.0, "end": 2.2, "probability": 0.9}],
             timing.heard_key(second): [{"start": 2.0, "end": 3.0, "probability": 0.9}]}
    a, b = timing.apply_heard([first, second], found)
    assert a["end"] == a["words"][-1]["end"] == b["start"] == 2.0
    assert not timing.unheard({"lines": [a, b]})  # senão o computador ouviria de novo e perderia o resultado
