"""candidates.json (letras com tempo) ou lines.txt, + lead.flac -> align.json. Uso: python -m karaoke.gpu.align <pasta> <idioma>"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import stable_whisper

from karaoke.timing import best_fit, shifted, windows


def voiced_intervals(path: Path, hop: float = 0.05) -> list:
    audio, rate = sf.read(path, always_2d=True)
    mono = audio.mean(axis=1)
    size = int(rate * hop)
    rms = np.array([np.sqrt(np.mean(mono[i:i + size] ** 2)) for i in range(0, len(mono), size)])
    if not rms.size or rms.max() < 1e-4:
        return []
    loud = rms > 0.1 * np.percentile(rms, 95)
    spans = []
    for i in np.flatnonzero(loud):
        start, end = i * hop, (i + 1) * hop
        if spans and start - spans[-1][1] < 0.5:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    return [[round(float(s), 3), round(float(e), 3)] for s, e in spans if e - s >= 0.2]


def main(song: Path, language: str):
    lead = str(song / "lead.flac")
    voiced = voiced_intervals(song / "lead.flac")
    anchors = song / "candidates.json"
    model = stable_whisper.load_model("large-v3-turbo")
    choice, shift = None, 0.0
    if anchors.exists():
        candidates = json.loads(anchors.read_text())
        choice, shift = best_fit(candidates, voiced)
        segments = windows(shifted(candidates[choice], shift))
        result = model.align_words(lead, segments, language=language, regroup=False)  # 1 segmento = 1 linha
    else:
        result = model.align(lead, (song / "lines.txt").read_text(), language=language, original_split=True)
    lines = None
    if result is not None:
        lines = [
            {
                "text": s.text.strip(),
                "start": round(float(s.start), 3),
                "end": round(float(s.end), 3),
                "words": [
                    {"text": w.word, "start": round(float(w.start), 3), "end": round(float(w.end), 3),
                     "probability": float(w.probability or 0)}
                    for w in s.words
                ],
            }
            for s in result.segments
        ]
    out = {"lines": lines, "voiced": voiced, "choice": choice, "shift": shift}
    (song / "align.json").write_text(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
