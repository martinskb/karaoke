// No app da TV, quem desenha a tela de cantar é o Android (fire/Palco.java): a página só manda o que mostrar.
// Fora dele window.Palco não existe e a página desenha sozinha.
import { curve } from "./lane.js";

export const stage = () => window.Palco ?? null;

const dots = () => devicePixelRatio || 1;
const pen = () => Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });

// qualquer cor do CSS (hsl, color-mix, var) no número que o Android entende
let probe;
export function colorOf(css) {
  probe ??= { node: document.body.appendChild(Object.assign(document.createElement("i"), { hidden: true })), g: pen() };
  probe.node.style.color = "";
  probe.node.style.color = css;
  probe.g.fillStyle = getComputedStyle(probe.node).color;
  probe.g.fillRect(0, 0, 1, 1);
  const [r, g, b] = probe.g.getImageData(0, 0, 1, 1).data;
  return (0xff << 24) | (r << 16) | (g << 8) | b;
}

// a letra como a página a dividiu: linhas, tamanho e cor de cada frase
export function sheet(box, lines) {
  const base = parseFloat(getComputedStyle(box).fontSize);
  return lines.map(({ start, end }, i) => ({
    start, end,
    scale: parseFloat(getComputedStyle(box.items[i]).fontSize) / base,
    color: colorOf(getComputedStyle(box.rows[i][0].ink).color),
    rows: box.rows[i].map(({ parts }) => parts.map((part) => [part.text, part.start, part.end, part.fill ?? []])),
  }));
}

export function open({ box, timing, title, singer, cover, call }) {
  const colors = Object.fromEntries(["fundo", "faixa", "baixo", "ambar", "claro"].map((name) => [name, colorOf(`var(--${name})`)]));
  stage().open(JSON.stringify({
    burst: 0, bursts: [], // só o app versão 3 lê (e exige): tirar quando nenhum aparelho estiver nela
    ...colors, cover: colorOf(cover || "var(--ambar)"), call, title, singer, offset: timing.offset,
    width: Math.round(innerWidth * dots()), size: Math.round(parseFloat(getComputedStyle(box).fontSize) * dots()), lines: sheet(box, timing.lines),
  }));
}

// altura de cada nota de 0 a 1, na mesma escala da linha da página
export function melody(data) {
  const { notes, sung } = curve(data);
  const pitches = data.midi.filter((v) => v !== null).sort((a, b) => a - b);
  const low = (pitches[Math.floor(pitches.length * 0.02)] ?? 54) - 1;
  const high = (pitches[Math.floor(pitches.length * 0.98)] ?? 66) + 1;
  stage().melody(JSON.stringify({
    hop: data.hop, sung: sung.map(Number), notes: notes.map((n) => +((Math.min(high, Math.max(low, n)) - low) / (high - low)).toFixed(3)),
  }));
}

const load = (url) => new Promise((resolve, reject) => {
  const image = new Image();
  image.crossOrigin = "anonymous";
  Object.assign(image, { onload: () => resolve(image), onerror: reject, src: url });
});

function canvas(width, height) {
  const node = Object.assign(document.createElement("canvas"), { width: Math.round(width), height: Math.round(height) });
  return [node, node.getContext("2d")];
}

// cartaz, capa pequena e rua: as mesmas figuras da página, prontas
export async function pictures({ poster, art, road }) {
  if (!poster.hidden) stage().picture("poster", poster.toDataURL("image/jpeg", 0.92));
  if (art) {
    const image = await load(art).catch(() => null);
    if (image) {
      const [w, h] = [0.13, 0.15].map((part) => innerHeight * part * dots());
      const [node, g] = canvas(w, h);
      const scale = Math.max(w / image.width, h / image.height);
      g.drawImage(image, (w - image.width * scale) / 2, (h - image.height * scale) / 2, image.width * scale, image.height * scale);
      stage().picture("sleeve", node.toDataURL("image/jpeg", 0.92));
    }
  }
  const ink = (name) => { const v = colorOf(`var(--${name})`); return `rgb(${(v >> 16) & 255} ${(v >> 8) & 255} ${v & 255})`; };
  const inks = { walls: ink("baixo"), dark: ink("faixa"), lit: ink("ambar") };
  const [w, h] = [innerWidth * dots(), innerHeight * 0.17 * dots()];
  for (const [i, kind] of ["dark", "lit"].entries()) {
    const svg = road.querySelectorAll("svg")[i].outerHTML
      .replace("<svg", `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"`)
      .replace(/class="(walls|dark|lit)"/g, (_, name) => `fill="${inks[name]}"`);
    const image = await load(`data:image/svg+xml,${encodeURIComponent(svg)}`);
    const [node, g] = canvas(w, h);
    g.drawImage(image, 0, 0, w, h);
    stage().picture(kind, node.toDataURL("image/png"));
  }
}
