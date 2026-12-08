// Pílulas: cada nota do original é um bloco que se enche onde você acertou.
import { toNotes } from "./notes.js";
import { distance } from "./score.js";

const BEFORE = 2;
const AFTER = 4;
const THICK = 16;

export function createLane(canvas, melody) {
  const notes = toNotes(melody);
  // altura fixa por música, para as notas não pularem enquanto rolam
  const pitches = notes.map((n) => n.note).sort((a, b) => a - b);
  const low = (pitches[Math.floor(pitches.length * 0.02)] ?? 54) - 3;
  const high = (pitches[Math.floor(pitches.length * 0.98)] ?? 66) + 3;

  return function draw(now, { score, sung, mic, accent, accent2 }) {
    const ratio = devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const g = canvas.getContext("2d");
    g.scale(ratio, ratio);
    const x = (t) => ((t - now + BEFORE) / (BEFORE + AFTER)) * width;
    const y = (n) => height - THICK - ((Math.min(high, Math.max(low, n)) - low) / (high - low)) * (height - 2 * THICK);
    const gradient = g.createLinearGradient(0, 0, width, 0);
    gradient.addColorStop(0, accent);
    gradient.addColorStop(0.6, accent2);

    for (const note of notes) {
      if (note.end < now - BEFORE || note.start > now + AFTER) continue;
      const left = x(note.start);
      const top = y(note.note) - THICK / 2;
      const size = Math.max(x(note.end) - left - 2, THICK / 2);
      g.fillStyle = "#ffffff59";
      g.beginPath();
      g.roundRect(left, top, size, THICK, THICK / 2);
      g.fill();
      if (note.start >= now) continue;
      g.save();
      g.clip(); // o enchimento respeita as pontas redondas
      g.fillStyle = gradient;
      if (!mic) {
        g.globalAlpha = 0.55;
        g.fillRect(left, top, x(now) - left, THICK);
      } else {
        for (let f = Math.round(note.start / melody.hop); f * melody.hop < Math.min(note.end, now); f++) {
          const hit = score.hit(f);
          if (!hit) continue;
          g.globalAlpha = hit;
          g.fillRect(x(f * melody.hop), top, x(melody.hop) - x(0) + 0.5, THICK);
        }
      }
      g.restore();
    }

    g.fillStyle = "#ffffff55";
    g.fillRect(x(now) - 1, 0, 2, height);
    if (sung === null) return;
    // tua voz: um ponto na oitava da nota que está valendo
    const target = melody.midi[Math.floor(now / melody.hop)] ?? (low + high) / 2;
    g.shadowColor = g.fillStyle = "#fff";
    g.shadowBlur = 16;
    g.beginPath();
    g.arc(x(now), y(target + distance(sung, target)), 7, 0, 2 * Math.PI);
    g.fill();
    g.shadowBlur = 0;
  };
}
