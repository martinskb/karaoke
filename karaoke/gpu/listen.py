"""timing.json + lead.flac -> ouvido.json: ouve a voz e marca o tempo de cada palavra das frases ainda não ouvidas.
Uso: python -m karaoke.gpu.listen <pasta> <idioma>"""
import json
import subprocess
import sys
import time
from pathlib import Path

import librosa
import numpy as np

from karaoke.timing import heard_key

RATE = 16000
HOP = 320  # 20 ms
HOT, COOL = 70, 66  # °C: este notebook já desligou sozinho com a placa trabalhando sem parar perto dos 90
BREATH = 0.06  # s
BITE = 1  # frases entre uma olhada e outra na temperatura: em 2 s de trabalho ela sobe uns 14 °C


def temperature() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(float(out.split()[0]))
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0  # sem placa NVIDIA


def rest(read=temperature, sleep=time.sleep):
    """Placa quente: espera esfriar, no máximo 30 s por vez."""
    if read() < HOT:
        return
    for _ in range(10):
        sleep(3)
        if read() <= COOL:
            return


def windows(lines: list, offset: float, wanted: list) -> list:
    """O trecho de áudio de cada frase: um pouco de folga, dividindo a pausa com as vizinhas. Nunca se sobrepõem."""
    spans, edge = [], 0.0
    for i in wanted:
        start, end = lines[i]["start"] + offset, lines[i]["end"] + offset
        before = lines[i - 1]["end"] + offset if i else 0.0
        after = lines[i + 1]["start"] + offset if i + 1 < len(lines) else end + 1
        begin = max(start - 0.25, min((before + start) / 2, start), edge, 0.0)
        edge = max(min(end + 0.4, (end + after) / 2), begin + 0.2)
        spans.append({"start": round(begin, 3), "end": round(edge, 3), "text": lines[i]["text"]})
    return spans


def sound(audio):
    """Quanto o som muda e quão forte é, a cada 20 ms. Nota segurada quase não muda."""
    shape = librosa.feature.mfcc(y=audio, sr=RATE, n_mfcc=13, hop_length=HOP, n_fft=1024)[1:]
    change = np.linalg.norm(np.diff(shape, axis=1, prepend=shape[:, :1]), axis=0)
    change = np.convolve(change, np.ones(3) / 3, mode="same")
    return change, librosa.feature.rms(y=audio, frame_length=1024, hop_length=HOP)[0]


def stretch(words: list, loud, limit: float) -> list:
    """O fim ouvido costuma vir cedo: a palavra vai até a voz parar, ou até a próxima."""
    done = []
    for k, word in enumerate(words):
        end, stop = word["end"], words[k + 1]["start"] if k + 1 < len(words) else limit
        level = loud[int(word["start"] * RATE / HOP):int(end * RATE / HOP) + 1]
        floor = 0.3 * float(np.median(level)) if len(level) else 0.0
        while floor > 0 and end + 0.02 <= stop and int(end * RATE / HOP) < len(loud) and loud[int(end * RATE / HOP)] > floor:
            end += 0.02
        done.append(word | {"end": round(max(word["end"], end), 3)})
    return done


def held(word: dict, change) -> list | None:
    """Como a cor anda dentro de uma palavra comprida: a fração dela já cantada em instantes iguais, do início ao fim."""
    length = word["end"] - word["start"]
    if length < 0.4:
        return None
    part = change[int(word["start"] * RATE / HOP):int(word["end"] * RATE / HOP) + 1]
    if len(part) < 8:
        return None
    # um terço anda com o relógio: a cor nunca para de vez
    speed = part / (part.sum() or 1) * 2 / 3 + 1 / 3 / len(part)
    at = np.concatenate([[0], np.cumsum(speed)])
    n = min(16, int(length / 0.12))
    return [round(float(v), 3) for v in np.interp(np.linspace(0, len(part), n + 1)[1:-1], np.arange(len(at)), at)]


def spread_load(blocks, breath=BREATH, sleep=time.sleep):
    """Um respiro depois de cada camada: o pico de meio segundo é que esquenta (59 -> 83 °C), não o total."""
    import torch

    def breathe(*_):
        torch.cuda.synchronize()  # sem isso o trabalho só se acumula na fila da placa
        sleep(breath)

    for block in blocks:
        block.register_forward_hook(breathe)


def align(model, audio, spans: list, language: str) -> list:
    """Um segmento por trecho (None onde não deu). Tudo junto é mais rápido; se a biblioteca se perde, um de cada vez."""
    try:
        result = model.align_words(audio, spans, language=language, regroup=False)
        if result and len(result.segments) == len(spans):
            return result.segments
    except Exception as error:  # tempos fora de ordem em uma frase derrubam a música toda
        print("alinhando uma frase de cada vez:", type(error).__name__, file=sys.stderr)
    return [align(model, audio, [span], language)[0] for span in spans] if len(spans) > 1 else [None]


def listen(model, audio, timing: dict, language: str) -> dict:
    lines, offset = timing["lines"], timing["offset"]
    wanted = [i for i, line in enumerate(lines) if line.get("ouvida") != heard_key(line) and line["text"].split()]
    if not wanted:
        return {}
    change, loud = sound(audio)
    # japonês aqui já está em letras latinas; lidas como italiano, as sílabas batem
    language = "it" if language == "ja" else language
    found = {}
    spans, segments = windows(lines, offset, wanted), []
    for k in range(0, len(spans), BITE):
        rest()
        segments += align(model, audio, spans[k:k + BITE], language)
    for i, segment in zip(wanted, segments):
        words = [{"start": round(float(w.start), 3), "end": round(float(w.end), 3), "probability": min(0.999, float(w.probability or 0))}
                 for w in segment.words] if segment else []
        after = lines[i + 1]["start"] + offset if i + 1 < len(lines) else len(audio) / RATE
        words = stretch(words, loud, max(after, words[-1]["end"])) if words else []
        found[heard_key(lines[i])] = [
            {"start": round(w["start"] - offset, 3), "end": round(w["end"] - offset, 3), "probability": w["probability"], "fill": held(w, change)}
            for w in words]
    return found


def main(song: Path, language: str):
    import stable_whisper
    import torch

    rest()
    timing = json.loads((song / "timing.json").read_text())
    device = "cuda" if torch.cuda.is_available() else "cpu"
    with torch.device(device):
        model = stable_whisper.load_model("large-v3-turbo", device=device, cpu_preload=False)
    if device == "cuda":
        spread_load([*model.encoder.blocks, *model.decoder.blocks])
    audio, _ = librosa.load(song / "lead.flac", sr=RATE, mono=True)
    (song / "ouvido.json").write_text(json.dumps(listen(model, audio, timing, language)))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
