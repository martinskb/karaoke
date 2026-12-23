"""Áudios leves: um arquivo por modo da TV e uma faixa por voz para o computador."""
import os
import subprocess
from pathlib import Path

STEMS = ("instrumental", "backing", "lead")


def make(song: Path):
    # os três modos da TV: "tv" é só a base, "apoio" soma os vocais de apoio e "guia" também a voz principal
    for name, tracks in (("tv", STEMS[:1]), ("apoio", STEMS[:2]), ("guia", STEMS),
                         ("coro", STEMS[1:2]), ("voz", STEMS[2:])):  # com "tv", as três faixas do computador
        out, part = song / f"{name}.m4a", song / f"{name}.parte"
        if out.exists():
            continue
        inputs = [arg for track in tracks for arg in ("-i", song / f"{track}.flac")]
        mix = f"amix=inputs={len(tracks)}:normalize=0,alimiter=limit=0.95:level=false"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", mix, "-c:a", "aac",
                        "-b:a", "160k", "-movflags", "+faststart", "-f", "mp4", part],
                       check=True, capture_output=True, text=True)
        os.replace(part, out)
