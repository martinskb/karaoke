"""candidates.json (letras com tempo) ou lines.txt, + lead.flac -> align.json. Uso: python -m karaoke.gpu.align <pasta> <idioma>"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import stable_whisper
import torch
import whisper

from karaoke.romaji import has_japanese
from karaoke.timing import best_fit, pick_language, repair, shifted, windows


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


def voice_language(model, path: str, voiced: list, chosen: str) -> str:
    audio = whisper.load_audio(path)  # 16 kHz
    sung = [audio[int(s * 16000):int(e * 16000)] for s, e in voiced]  # sem a introdução muda
    if not sung:
        return chosen
    clip = whisper.pad_or_trim(np.concatenate(sung))
    mel = whisper.log_mel_spectrogram(clip, n_mels=model.dims.n_mels).to(model.device)
    return pick_language(model.detect_language(mel)[1], chosen)


def _word(w, offset: float = 0.0) -> dict:
    return {"text": w.word, "start": round(float(w.start) + offset, 3), "end": round(float(w.end) + offset, 3),
            "probability": float(w.probability or 0)}


def main(song: Path, language: str):
    lead = str(song / "lead.flac")
    voiced = voiced_intervals(song / "lead.flac")
    anchors = song / "candidates.json"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    # o modelo nasce direto na placa: passando pela RAM, só carregar pedia mais de 6 GB e o Linux matava tudo
    with torch.device(device):
        model = stable_whisper.load_model("large-v3-turbo", device=device, cpu_preload=False)
    choice, shift, segments = None, 0.0, None
    if anchors.exists():
        candidates = json.loads(anchors.read_text())
        choice, shift = best_fit(candidates, voiced)
        segments = windows(shifted(candidates[choice], shift), voiced)
        result = model.align_words(lead, segments, language=language, regroup=False)  # 1 segmento = 1 linha
    elif (song / "lines.txt").exists() and has_japanese((song / "lines.txt").read_text()):
        result = model.align(lead, (song / "lines.txt").read_text(), language=language, original_split=True)
    else:  # sem letra, ou texto sem tempos: transcreve
        language = voice_language(model, lead, voiced, language)
        result = model.transcribe(lead, language=language, condition_on_previous_text=False)
    lines = None
    if result is not None:
        lines = [
            {
                "text": s.text.strip(),
                "start": round(float(s.start), 3),
                "end": round(float(s.end), 3),
                "words": [_word(w) for w in s.words],
            }
            for s in result.segments
        ]
        audio, rate = sf.read(lead, always_2d=True)
        with tempfile.TemporaryDirectory() as tmp:
            def realign(i):
                # a janela da linha: a do LRCLIB, ou até a linha seguinte
                span = segments[i] if segments and len(segments) == len(lines) else {
                    "start": lines[i]["start"],
                    "end": lines[i + 1]["start"] if i + 1 < len(lines) else lines[i]["end"] + 2}
                begin = max(span["start"] - 0.4, 0)
                clip = str(Path(tmp) / "line.wav")
                sf.write(clip, audio[int(begin * rate):int((span["end"] + 0.1) * rate)], rate)
                again = model.align(clip, lines[i]["text"], language=language, regroup=False)
                if again is None:
                    return []
                return [_word(w, begin) for s in again.segments for w in s.words]

            lines = repair(lines, realign, voiced)
    out = {"lines": lines, "voiced": voiced, "choice": choice, "shift": shift, "language": language}
    (song / "align.json").write_text(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
