import numpy as np


def to_midi(hz, periodicity, rms) -> list:
    """Nota MIDI por quadro; None onde o original não está cantando."""
    quiet = 0.05 * float(np.percentile(rms, 95))
    return [
        round(float(69 + 12 * np.log2(f / 440)), 2) if p >= 0.5 and r >= quiet else None
        for f, p, r in zip(hz, periodicity, rms)
    ]
