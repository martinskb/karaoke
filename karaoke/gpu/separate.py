"""source.* -> instrumental.flac, lead.flac, backing.flac. Uso: python -m karaoke.gpu.separate <pasta>"""
import shutil
import subprocess
import sys
from pathlib import Path

from audio_separator.separator import Separator

MODELS = Path(__file__).resolve().parents[2] / "models"
VOCALS_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
KARAOKE_MODEL = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"


def main(song: Path):
    tmp = song / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    wav = tmp / "source.wav"
    source = next(song.glob("source.*"))
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(source), "-ar", "44100", "-ac", "2", str(wav)], check=True)

    sep = Separator(output_dir=str(tmp), output_format="FLAC", model_file_dir=str(MODELS),
                    use_autocast=True, mdxc_params={"segment_size": 256, "override_model_segment_size": False,
                                                    "batch_size": 1, "overlap": 2, "pitch_shift": 0})
    sep.load_model(model_filename=VOCALS_MODEL)
    sep.separate(str(wav), {"Vocals": "vocals", "Instrumental": "instrumental"})
    sep.load_model(model_filename=KARAOKE_MODEL)
    sep.separate(str(tmp / "vocals.flac"), {"Vocals": "lead", "Instrumental": "backing"})

    outputs = [tmp / f"{n}.flac" for n in ("instrumental", "lead", "backing")]
    if missing := [p.name for p in outputs if not p.exists()]:
        sys.exit(f"separação não gerou: {', '.join(missing)}")
    for p in outputs:  # só move quando os três existem
        p.replace(song / p.name)
    shutil.rmtree(tmp)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
