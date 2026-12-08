// Faixa de notas: 2 s para trás, 4 s para a frente.
import { distance } from "./score.js";

const BEFORE = 2;
const AFTER = 4;

export function drawLane(canvas, melody, now, trail) {
  const width = (canvas.width = canvas.clientWidth);
  const height = (canvas.height = canvas.clientHeight);
  const g = canvas.getContext("2d");
  const first = Math.max(0, Math.floor((now - BEFORE) / melody.hop));
  const frames = melody.midi.slice(first, Math.ceil((now + AFTER) / melody.hop));
  const notes = frames.filter((n) => n !== null);
  const low = (notes.length ? Math.min(...notes) : 54) - 3;
  const high = (notes.length ? Math.max(...notes) : 66) + 3;
  const x = (t) => ((t - now + BEFORE) / (BEFORE + AFTER)) * width;
  const y = (n) => height - ((n - low) / (high - low)) * height;

  g.fillStyle = "#8ab4ff";
  frames.forEach((note, i) => {
    if (note !== null) g.fillRect(x((first + i) * melody.hop), y(note) - 4, x(melody.hop) - x(0) + 1, 8);
  });
  g.fillStyle = "#fff";
  g.fillRect(x(now), 0, 2, height);

  for (const { t, note } of trail) {
    if (note === null) continue;
    const ref = melody.midi[Math.floor(t / melody.hop)];
    // desenha na oitava da referência; sem referência, na oitava do meio da faixa
    const target = ref ?? (low + high) / 2;
    const off = distance(note, target);
    g.fillStyle = ref === null || ref === undefined ? "#888" : Math.abs(off) <= 1 ? "#5ee06a" : "#ff7a59";
    g.beginPath();
    g.arc(x(t), y(target + off), 4, 0, 2 * Math.PI);
    g.fill();
  }
}
