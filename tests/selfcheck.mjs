// Prova real: a voz original pontuada contra a própria melodia. Uso: node tests/selfcheck.mjs data/songs/<id>
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { detectPitch } from "../web/pitch.js";
import { createScore } from "../web/score.js";

const dir = process.argv[2];
const RATE = 48000;
const raw = execFileSync("ffmpeg", ["-v", "error", "-i", `${dir}/lead.flac`, "-ac", "1", "-ar", `${RATE}`, "-f", "f32le", "-"], { maxBuffer: 1 << 28 });
const audio = new Float32Array(raw.buffer, raw.byteOffset, raw.length / 4);
const melody = JSON.parse(readFileSync(`${dir}/melody.json`));
const scores = { original: createScore(melody), silencio: createScore(melody), "3 semitons": createScore(melody) };
for (let i = 0; i < melody.midi.length; i++) {
  if (melody.midi[i] === null) continue;
  const t = (i + 0.5) * melody.hop;
  const start = Math.max(0, Math.round(t * RATE) - 1024);
  const window = audio.subarray(start, start + 2048);
  const note = window.length === 2048 ? detectPitch(window, RATE) : null;
  scores.original.add(t, note);
  scores.silencio.add(t, null);
  scores["3 semitons"].add(t, note === null ? null : note + 3);
}
for (const [name, score] of Object.entries(scores)) console.log(name, score.total());
