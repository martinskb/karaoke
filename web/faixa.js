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

// troca de tela: a faixa âmbar cresce até cobrir tudo, a tela muda por baixo e ela sai pela direita
export async function curtain(swap) {
  if (still()) return swap();
  const band = sheet("curtain");
  const run = (frames, duration, easing) => {
    const animation = band.animate(frames.map((transform) => ({ transform, visibility: "visible" })), { duration, easing, fill: "forwards" });
    // aba escondida no meio: a troca acontece do mesmo jeito
    return Promise.race([animation.finished, new Promise((done) => setTimeout(done, duration + 150))]).then(() => animation);
  };
  band.style.transformOrigin = "50% 40%";
  const cover = await run(["scaleY(0)", "scaleY(1)"], 230, "cubic-bezier(.6, 0, .8, .4)");
  await swap();
  band.style.transformOrigin = "100% 50%";
  const open = await run(["scaleX(1)", "scaleX(0)"], 460, EASE);
  cover.cancel();
  open.cancel();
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
