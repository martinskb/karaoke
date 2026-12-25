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

from karaoke.gpu.listen import rest, spread_load
from karaoke.romaji import has_japanese
from karaoke.timing import anchor_shift, best_fit, holes, sung, pick_language, repair, shifted, speech_end, windows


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


def spoken_intros(model, audio, rate: int, lrc: list, voiced: list, language: str, tmp: str) -> list:
    """Frase marcada pelo banco sobre um trecho longo: se há fala antes do canto, separa as duas."""
    found = []
    for i, line in enumerate(lrc):
        until = lrc[i + 1]["start"] if i + 1 < len(lrc) else line["end"]
        if until - line["start"] < 10:
            continue
        begin = max(line["start"] - 0.4, 0)
        clip = str(Path(tmp) / "long.wav")
        sf.write(clip, audio[int(begin * rate):int((until + 0.1) * rate)], rate)
        segments = model.transcribe(clip, language=language, condition_on_previous_text=False).segments
        words = [_word(w, begin) for s in segments for w in s.words]
        k = speech_end(words, line["text"])
        if not k:
            continue
        sung_at = words[k]["start"]
        # só vale se houve mesmo voz antes (em solo instrumental o que "se ouve" é invenção)
        if sum(max(0, min(e, sung_at) - max(s, line["start"])) for s, e in voiced) < 4:
            continue
        speech, used = [], 0
        for segment in segments:
            part = words[used:min(used + len(segment.words), k)]
            used += len(segment.words)
            if part:
                speech.append({"text": "".join(w["text"] for w in part).strip(),
                               "start": part[0]["start"], "end": part[-1]["end"], "words": part})
        sf.write(clip, audio[int((sung_at - 0.2) * rate):int((until + 0.1) * rate)], rate)
        again = model.align(clip, line["text"], language=language, regroup=False)
        sung = [_word(w, sung_at - 0.2) for s in again.segments for w in s.words] if again else words[k:]
        found.append({"index": i, "speech": speech, "line": {
            "text": line["text"], "start": sung[0]["start"], "end": sung[-1]["end"], "words": sung}})
    return found


def _anchored(model, lead: str, lrc: list, language: str, fallback: float) -> float:
    # ouve 60 s a partir da primeira linha da letra: com uma introdução longa (fala, skit) os primeiros 60 s não têm canto
    begin = max(0.0, lrc[0]["start"] + fallback - 3) if lrc else 0.0
    info = sf.info(lead)
    audio, rate = sf.read(lead, start=int(begin * info.samplerate), frames=int(60 * info.samplerate), always_2d=True)
    with tempfile.TemporaryDirectory() as tmp:
        clip = str(Path(tmp) / "start.wav")
        sf.write(clip, audio.mean(1), rate)
        parts = model.transcribe(clip, language=language, condition_on_previous_text=False).segments
    found = anchor_shift([{"text": s.text, "start": begin + float(s.start)} for s in parts], lrc,
                         limit=(lrc[0]["start"] if lrc else 0) + 55)
    return fallback if found is None else found


def fill_holes(model, audio, rate: int, lines: list, voiced: list, language: str, tmp: str) -> list:
    """O modelo às vezes pula um trecho cantado: ouve cada um deles sozinho e completa."""
    found = []
    for start, end in holes(sung(lines, voiced), voiced):
        begin = max(start - 0.2, 0)
        clip = str(Path(tmp) / "hole.wav")
        sf.write(clip, audio[int(begin * rate):int((end + 0.2) * rate)], rate)
        for s in model.transcribe(clip, language=language, condition_on_previous_text=False).segments:
            words = [_word(w, begin) for w in s.words]
            # menos de meio segundo é sobra de uma frase vizinha
            if words and s.text.strip() and words[-1]["end"] - words[0]["start"] >= 0.6:
                found.append({"text": s.text.strip(), "start": words[0]["start"], "end": words[-1]["end"], "words": words})
    return sorted(lines + found, key=lambda line: line["start"])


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
    model.encoder.register_forward_pre_hook(lambda *_: rest())
    if device == "cuda":
        spread_load(model.encoder.blocks)
        spread_load(model.decoder.blocks, 0.004)  # escreve palavra por palavra: são centenas de passadas curtas
    choice, shift, segments, heard = None, 0.0, None, False
    if anchors.exists():
        candidates = json.loads(anchors.read_text())
        choice, shift = best_fit(candidates, voiced)
        # onde há voz não basta (música cantada o tempo todo encaixa em qualquer deslocamento): ouve o começo
        shift = _anchored(model, lead, candidates[choice], language, shift)
        segments = windows(shifted(candidates[choice], shift), voiced)
        result = model.align_words(lead, segments, language=language, regroup=False)  # 1 segmento = 1 linha
    elif (song / "lines.txt").exists() and has_japanese((song / "lines.txt").read_text()):
        result = model.align(lead, (song / "lines.txt").read_text(), language=language, original_split=True)
    else:  # sem letra, ou texto sem tempos: transcreve
        heard = True
        language = voice_language(model, lead, voiced, language)
        result = model.transcribe(lead, language=language, condition_on_previous_text=False)
    lines, spoken = None, []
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
            if heard:
                lines = fill_holes(model, audio, rate, lines, voiced, language, tmp)
            if segments:
                lrc = shifted(candidates[choice], shift)
                spoken = spoken_intros(model, audio, rate, lrc, voiced, language, tmp)
    out = {"lines": lines, "voiced": voiced, "choice": choice, "shift": shift, "language": language, "spoken": spoken}
    (song / "align.json").write_text(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
