from karaoke.melody import to_midi


def test_to_midi_gates_silence_and_noise():
    got = to_midi([440, 220, 440, 440], [0.9, 0.9, 0.2, 0.9], [0.3, 0.3, 0.3, 0.001])
    assert got == [69.0, 57.0, None, None]
