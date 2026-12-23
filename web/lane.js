// Onda de afinação da voz original, discreta, junto da barra de progresso: uma curva só, sem cortes,
// mais clara onde se canta. Com microfone, o que passou acende onde você acertou.
import { distance } from "./score.js";

const BEFORE = 2;
const AFTER = 4;
const BREATH = 0.35; // pausa menor que isso conta como canto
const SOFT = 0.12; // segundos de alisamento para cada lado

// a curva inteira, calculada uma vez por música: { notes: altura por quadro, sung: se há canto ali }
export function curve({ hop, midi }) {
  const voiced = midi.flatMap((v, i) => (v === null ? [] : [i]));
  const notes = new Array(midi.length).fill(voiced.length ? midi[voiced[0]] : 60);
  const sung = new Array(midi.length).fill(false);
  voiced.forEach((at, k) => {
    const to = voiced[k + 1] ?? midi.length;
    const target = midi[to] ?? midi[at];
    const breath = to < midi.length && (to - at) * hop <= BREATH;
    for (let i = at; i < to; i++) { // na pausa, desliza até a próxima nota
      const u = (i - at) / (to - at);
      notes[i] = midi[at] + (target - midi[at]) * u * u * (3 - 2 * u);
      sung[i] = i === at || breath;
    }
  });
  const radius = Math.max(1, Math.round(SOFT / hop));
  const smooth = (values) => values.map((_, i) => {
    const near = values.slice(Math.max(0, i - radius), i + radius + 1);
    return near.reduce((a, b) => a + b) / near.length;
  });
  return { notes: smooth(smooth(notes)), sung };
}

// curva e alcance da voz, uma conta só para a linha e para as faixas do fundo
const shapes = new WeakMap();
function shapeOf(melody) {
  if (shapes.has(melody)) return shapes.get(melody);
  // altura fixa por música, para a linha não pular enquanto rola
  const pitches = melody.midi.filter((v) => v !== null).sort((a, b) => a - b);
  const low = (pitches[Math.floor(pitches.length * 0.02)] ?? 54) - 1;
  const high = (pitches[Math.floor(pitches.length * 0.98)] ?? 66) + 1;
  const shape = { ...curve(melody), low, high };
  shapes.set(melody, shape);
  return shape;
}

// As faixas do fundo dançam com a voz: cada uma repete a altura da nota um instante depois da vizinha,
// e a melodia atravessa a tela como onda. Só transform.
const BARS = 14;
export function createWave(box, melody) {
  const { notes, sung, low, high } = shapeOf(melody);
  const bars = Array.from({ length: BARS }, () => document.createElement("i"));
  const levels = new Array(BARS).fill(0);
  box.replaceChildren(...bars);
  return (now, strong) => bars.forEach((bar, k) => {
    const at = Math.floor((now - k * 0.075) / melody.hop);
    const height = sung[at] ? 0.3 + 0.7 * Math.max(0, Math.min(1, (notes[at] - low) / (high - low))) : 0.05;
    const next = levels[k] + (height * (strong ? 1 : 0.7) - levels[k]) * 0.16;
    if (Math.abs(next - levels[k]) < 0.001) return;
    levels[k] = next;
    bar.style.transform = `scaleY(${next.toFixed(3)})`;
  });
}

export function createLane(canvas, melody, maxRatio = 2) {
  const { notes, sung: singing, low, high } = shapeOf(melody);

  return function draw(now, { score, sung, mic, accent }) {
    const ratio = Math.min(devicePixelRatio || 1, maxRatio);
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    // só redimensiona quando muda: recriar a tela a cada quadro pesa e pisca
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const g = canvas.getContext("2d");
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, width, height);
    const x = (t) => ((t - now + BEFORE) / (BEFORE + AFTER)) * width;
    const y = (n) => height - 5 - ((Math.min(high, Math.max(low, n)) - low) / (high - low)) * (height - 10);
    const { hop } = melody;

    g.lineCap = g.lineJoin = "round";
    // as pontas somem aos poucos, sem corte seco na borda
    const faded = (color) => {
      const gradient = g.createLinearGradient(0, 0, width, 0);
      gradient.addColorStop(0, "transparent");
      gradient.addColorStop(0.12, color);
      gradient.addColorStop(0.85, color);
      gradient.addColorStop(1, "transparent");
      return gradient;
    };
    const stroke = (from, to, color, size) => {
      g.strokeStyle = faded(color);
      g.lineWidth = size;
      g.beginPath();
      for (let f = from; f <= to; f++) g.lineTo(x(f * hop), y(notes[f]));
      g.stroke();
    };
    const first = Math.max(0, Math.floor((now - BEFORE) / hop));
    const last = Math.min(notes.length - 1, Math.ceil((now + AFTER) / hop));
    // trechos seguidos de canto ou de pausa, emendados: a linha nunca se parte
    for (let from = first; from < last; ) {
      let to = from + 1;
      while (to < last && singing[to] === singing[from]) to++;
      stroke(from, to, singing[from] ? "#ffffff80" : "#ffffff1f", singing[from] ? 2.5 : 1.5);
      const done = Math.min(to, Math.floor(now / hop));
      if (singing[from] && done > from) {
        if (!mic) stroke(from, done, accent, 2.5);
        else for (let f = from; f < done; f++) if (score.hit(f) > 0.5) stroke(f, f + 1, accent, 2.5);
      }
      from = to;
    }

    const dot = (cy, color) => {
      g.fillStyle = color;
      g.beginPath();
      g.arc(x(now), cy, 4.5, 0, 2 * Math.PI);
      g.fill();
    };
    const at = Math.max(0, Math.min(notes.length - 1, Math.floor(now / hop)));
    dot(y(notes[at] ?? (low + high) / 2), accent);
    // tua voz: um ponto na oitava da nota que está valendo
    if (sung !== null) {
      const target = melody.midi[at] ?? notes[at];
      dot(y(target + distance(sung, target)), "#fff");
    }
  };
}
