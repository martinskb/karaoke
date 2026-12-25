"""source.* -> instrumental.flac, lead.flac, backing.flac. Uso: python -m karaoke.gpu.separate <pasta>"""
import shutil
import subprocess
import sys
from pathlib import Path

from audio_separator.separator import Separator

from karaoke.gpu.listen import rest, spread_load

MODELS = Path(__file__).resolve().parents[2] / "models"
# o BS-Roformer 1297 partia guitarra em duas e mandava metade para o coro
VOCALS_MODEL = "vocals_mel_band_roformer.ckpt"
KARAOKE_MODEL = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"


def load(sep, name: str):
    """Carrega o modelo com pausas: sem elas a placa passa dos 87 °C em meio minuto."""
    sep.load_model(model_filename=name)
    model = sep.model_instance.model_run
    model.register_forward_pre_hook(lambda *_: rest())
    if next(model.parameters()).is_cuda:
        spread_load([block for layer in model.layers for block in layer])


def clean(sep, base: Path):
    """Segunda passada: tira da base a voz que a primeira deixou. Gera instrumental.flac e rest.flac."""
    sep.separate(str(base), {"Vocals": "rest", "Other": "instrumental"})


def add(first: Path, second: Path, out: Path):
    # a sobra vai para os vocais de apoio, não para a voz principal, que vale a letra e a nota
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(first), "-i", str(second),
                    "-filter_complex", "amix=inputs=2:normalize=0:duration=first", str(out)], check=True)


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
    load(sep, VOCALS_MODEL)
    sep.separate(str(wav), {"Vocals": "vocals", "Other": "first"})
    clean(sep, tmp / "first.flac")
    load(sep, KARAOKE_MODEL)
    sep.separate(str(tmp / "vocals.flac"), {"Vocals": "lead", "Instrumental": "choir"})
    add(tmp / "choir.flac", tmp / "rest.flac", tmp / "backing.flac")

    outputs = [tmp / f"{n}.flac" for n in ("instrumental", "lead", "backing")]
    if missing := [p.name for p in outputs if not p.exists()]:
        sys.exit(f"separação não gerou: {', '.join(missing)}")
    for p in outputs:  # só move quando os três existem
        p.replace(song / p.name)
    shutil.rmtree(tmp)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
