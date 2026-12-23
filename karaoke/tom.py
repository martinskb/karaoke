"""Muda o tom e a velocidade de uma faixa sem mexer na original. Sai em FLAC: codificar AAC levaria 10x mais."""
import os
import shutil
import subprocess
import threading
from pathlib import Path

RATE = 44100
KEEP = 24  # variantes guardadas (uns 25 MB cada)
_one = threading.Lock()  # o servidor é fraco: uma conversão por vez


def ffmpeg() -> str:
    if found := shutil.which("ffmpeg"):
        return found
    import imageio_ffmpeg  # a ponte não tem ffmpeg no sistema

    return imageio_ffmpeg.get_ffmpeg_exe()


def render(source: Path, folder: Path, tone: int, speed: int) -> Path:
    """tone em semitons, speed em % da velocidade original."""
    out = folder / f"{source.parent.name}.{source.stem}.{tone}.{speed}.flac"
    with _one:
        if out.exists() and out.stat().st_mtime >= source.stat().st_mtime:
            os.utime(out)
            return out
        folder.mkdir(parents=True, exist_ok=True)
        ratio = 2 ** (tone / 12)
        part = out.with_suffix(".parte")
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", source, "-af",
                        f"aresample={RATE},asetrate={RATE}*{ratio:.6f},aresample={RATE},atempo={speed / 100 / ratio:.6f},aformat=s16",
                        "-c:a", "flac", "-compression_level", "2", "-f", "flac", part],
                       check=True, capture_output=True, text=True, timeout=120)
        os.replace(part, out)
        for old in sorted(folder.glob("*.flac"), key=os.path.getmtime)[:-KEEP]:
            old.unlink()
    return out
