import pytest

pytest.importorskip("librosa")

from karaoke.gpu.listen import COOL, HOT, rest, spread_load, windows  # noqa: E402


def test_windows_follow_the_order_and_never_overlap():
    lines = [{"text": t, "start": s, "end": e} for t, s, e in (("a", 0.1, 2), ("b", 2.1, 4), ("c", 3.8, 5), ("d", 9, 10))]
    spans = windows(lines, 0.5, [0, 1, 2, 3])
    assert all(a["end"] <= b["start"] for a, b in zip(spans, spans[1:])) and all(s["end"] > s["start"] >= 0 for s in spans)
    assert spans[3]["start"] == 9.25 and spans[3]["end"] == 10.9


def test_a_hot_card_rests_until_it_cools():
    naps, heat = [], iter([HOT, HOT - 1, COOL, 0])
    rest(lambda: next(heat), naps.append)
    assert len(naps) == 2
    rest(lambda: HOT - 1, naps.append)
    assert len(naps) == 2
    rest(lambda: HOT + 20, naps.append)  # não esfria nunca: não fica preso
    assert len(naps) == 12


def test_every_layer_takes_a_breath(monkeypatch):
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "synchronize", lambda: None)
    model, naps = torch.nn.Module(), []
    for part in ("encoder", "decoder"):
        side = torch.nn.Module()
        side.blocks = torch.nn.ModuleList([torch.nn.Identity(), torch.nn.Identity()])
        setattr(model, part, side)
    spread_load(model, naps.append)
    for block in [*model.encoder.blocks, *model.decoder.blocks]:
        assert block(torch.ones(1)).item() == 1  # não muda o resultado
    assert len(naps) == 4
