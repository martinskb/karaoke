"""lead.flac -> melody.json. Uso: python -m karaoke.gpu.pitch <pasta>"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchcrepe

from karaoke.gpu.listen import rest, spread_load
from karaoke.melody import to_midi

HOP = 0.02


def main(song: Path):
    audio, rate = sf.read(song / "lead.flac", always_2d=True, dtype="float32")
    mono = audio.mean(axis=1)
    hop = round(rate * HOP)
    torchcrepe.load.model("cuda", "full")
    crepe = torchcrepe.infer.model
    crepe.register_forward_pre_hook(lambda *_: rest())
    spread_load([m for m in crepe.children() if isinstance(m, torch.nn.Conv2d)], 0.15)
    hz, periodicity = torchcrepe.predict(
        torch.from_numpy(mono)[None], rate, hop_length=hop, fmin=65, fmax=1000, model="full",
        return_periodicity=True, batch_size=512, device="cuda")
    periodicity = torchcrepe.filter.median(periodicity, 3)
    hz, periodicity = hz[0].cpu().numpy(), periodicity[0].cpu().numpy()
    rms = np.array([np.sqrt(np.mean(mono[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(mono) else 0.0
                    for i in range(len(hz))])
    tmp = song / "melody.tmp"
    tmp.write_text(json.dumps({"hop": HOP, "midi": to_midi(hz, periodicity, rms)}))
    tmp.replace(song / "melody.json")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
