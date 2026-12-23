// O que as três telas têm em comum: a cor da capa e as faixas que varrem a tela.
// Só transform e opacity: o Fire Stick não aguenta mais que isso.
import { bandLight } from "./palette.js";

const EASE = "cubic-bezier(.22, 1, .36, 1)";
const HUES = [218, 332, 145]; // sem capa: as cores do ícone
export const still = () => document.hidden || document.body.classList.contains("lite") || matchMedia("(prefers-reduced-motion: reduce)").matches;

function sheet(id) {
  const node = document.getElementById(id) ?? Object.assign(document.createElement("div"), { id, ariaHidden: "true" });
  if (!node.isConnected) document.body.prepend(node);
  return node;
}

// a cor nova entra varrendo da esquerda, por cima da antiga
let sweeping;
export function repaint(found) {
  const root = document.documentElement.style;
  const hues = found?.hues ?? HUES;
  hues.forEach((h, i) => {
    root.setProperty(`--sh${i}`, h);
    root.setProperty(`--sl${i}`, `${bandLight(h)}%`);
  });
  root.setProperty("--hue", hues[0]);
  sweeping?.finish();
  const settle = () => root.setProperty("--chao", "var(--fundo)");
  if (still()) return settle();
  const wash = sheet("wash");
  root.setProperty("--chao", getComputedStyle(document.body).backgroundColor);
  sweeping = wash.animate([{ transform: "scaleX(0)", visibility: "visible" }, { transform: "scaleX(1)", visibility: "visible" }], { duration: 480, easing: EASE });
  sweeping.onfinish = settle;
}

// a cor de cada pessoa: a mesma na vez, na chamada e no celular
const PEOPLE = [332, 205, 12, 275, 160, 235, 305, 125];
export function personColor(name) {
  const hue = PEOPLE[[...name.toLowerCase()].reduce((sum, letter) => sum * 31 + letter.codePointAt(0), 7) % PEOPLE.length];
  return `hsl(${hue} 62% ${bandLight(hue)}%)`;
}

// Troca de tela: a faixa cresce até cobrir tudo, a tela muda por baixo e ela sai pela direita.
// Com o nome de quem vai cantar, ela vem na cor da pessoa e chama antes de abrir.
export async function curtain(swap, name = "") {
  if (still()) return swap();
  const band = sheet("curtain");
  const call = sheet("call");
  const run = (node, frames, options) => {
    const animation = node.animate(frames.map((frame) => ({ visibility: "visible", ...frame })), { fill: "forwards", easing: EASE, ...options });
    // aba escondida no meio: a troca acontece do mesmo jeito
    return Promise.race([animation.finished, new Promise((done) => setTimeout(done, options.duration + 150))]).then(() => animation);
  };
  band.style.background = name ? personColor(name) : "";
  call.textContent = name;
  band.style.transformOrigin = "50% 40%";
  const cover = await run(band, [{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], { duration: 230, easing: "cubic-bezier(.6, 0, .8, .4)" });
  await swap();
  const called = name && (await run(call, [
    { transform: "translate3d(-40%, 0, 0)", opacity: 0, easing: EASE }, { transform: "none", opacity: 1, offset: 0.3 },
    { transform: "none", opacity: 1, offset: 0.8, easing: "ease-in" }, { transform: "translate3d(30%, 0, 0)", opacity: 0 }], { duration: 1300, easing: "linear" }));
  band.style.transformOrigin = "100% 50%";
  const open = await run(band, [{ transform: "scaleX(1)" }, { transform: "scaleX(0)" }], { duration: 460 });
  for (const animation of [cover, called, open]) animation && animation.cancel();
}

// entrada do refrão: a cor da voz toma o fundo do palco e baixa
export function burst(node) {
  if (still()) return;
  node.animate([{ transform: "scaleY(0)", opacity: 0.95, easing: EASE }, { transform: "scaleY(1)", opacity: 0.8, offset: 0.4 }, { transform: "scaleY(1)", opacity: 0 }], { duration: 900 });
}

const loadImage = (url) => new Promise((resolve, reject) => {
  const image = new Image();
  image.crossOrigin = "anonymous";
  Object.assign(image, { onload: () => resolve(image), onerror: reject, src: url });
});

// a capa grande da lista: a nova entra empurrando a antiga, do lado de onde a escolha veio
export async function swapCover(box, url, step = 1) {
  if (box.dataset.url === url) return;
  box.dataset.url = url;
  const image = await loadImage(url).catch(() => loadImage("icone.svg"));
  if (box.dataset.url !== url) return; // já escolheu outra
  const old = [...box.children];
  image.alt = "";
  box.append(image);
  const clear = () => old.forEach((node) => node.remove());
  if (still() || !old.length) return clear();
  old.at(-1).animate([{ transform: "none" }, { transform: `translate3d(0, ${-step * 100}%, 0)` }], { duration: 380, easing: EASE, fill: "forwards" });
  image.animate([{ transform: `translate3d(0, ${step * 100}%, 0)` }, { transform: "none" }], { duration: 380, easing: EASE }).onfinish = clear;
}

// A capa como cartaz atrás da letra: em tons da cor da tela, escura o bastante para o branco ler por cima.
const SIDE = 360;
export async function poster(canvas, url) {
  canvas.dataset.url = url ?? "";
  canvas.hidden = true;
  const image = url && (await loadImage(url).catch(() => null));
  if (!image || canvas.dataset.url !== url) return;
  canvas.width = canvas.height = SIDE;
  const g = canvas.getContext("2d");
  const cut = Math.min(image.width, image.height); // miniatura do YouTube é deitada: corta no meio
  g.drawImage(image, (image.width - cut) / 2, (image.height - cut) / 2, cut, cut, 0, 0, SIDE, SIDE);
  const pixels = g.getImageData(0, 0, SIDE, SIDE);
  const { data } = pixels;
  const light = new Uint8Array(SIDE * SIDE);
  let [low, high] = [255, 0];
  for (let i = 0; i < light.length; i++) {
    const v = (data[i * 4] * 77 + data[i * 4 + 1] * 150 + data[i * 4 + 2] * 29) >> 8;
    light[i] = v;
    if (v < low) low = v;
    if (v > high) high = v;
  }
  const hue = Number(getComputedStyle(document.documentElement).getPropertyValue("--hue")) || 218;
  const top = Math.min(46, bandLight(hue));
  const tones = Array.from({ length: 256 }, (_, v) => tone(hue, 0.58, (13 + (top - 13) * Math.max(0, Math.min(1, (v - low) / (high - low || 1)))) / 100));
  for (let i = 0; i < light.length; i++) [data[i * 4], data[i * 4 + 1], data[i * 4 + 2]] = tones[light[i]];
  g.putImageData(pixels, 0, 0);
  canvas.hidden = false;
}

function tone(h, s, l) {
  return [0, 8, 4].map((n) => {
    const k = (n + h / 30) % 12;
    return Math.round(255 * (l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
  });
}

// o número da contagem bate a cada segundo
export function beat(node, text) {
  if (node.textContent === text) return;
  node.textContent = text;
  if (text && !still()) node.animate([{ transform: "scale(1.5)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 320, easing: EASE });
}

// quanto do preparo já foi: cada etapa é um pedaço da faixa
const STEPS = { fila: 0.04, baixando: 0.2, separando: 0.45, analisando: 0.7, alinhando: 0.88 };
export function progressBar(state) {
  const bar = Object.assign(document.createElement("i"), { className: "bar" });
  bar.style.transform = `scaleX(${STEPS[state] ?? 0})`;
  return bar;
}
