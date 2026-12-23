// A rua de "Lá em casa": casas à noite. No palco, as janelas acendem conforme a música anda.
import { reveal } from "./sync.js";

const HIGH = 170;
const GROUND = 44; // a calçada, onde ficam os controles da TV
// largura, altura da parede, telhado (0 = laje) e o que há em cima
const HOUSES = [
  [120, 52, 40, "chimney"], [92, 74, 0, "tank"], [140, 44, 46, ""], [84, 66, 30, "antenna"], [110, 58, 0, "line"], [70, 0, 0, "palm"],
  [128, 60, 38, "antenna"], [96, 48, 42, "chimney"], [104, 80, 0, "dish"], [150, 46, 36, ""], [80, 70, 28, ""], [112, 54, 0, "tank"],
];
const TOPS = {
  chimney: (x, w, y, roof) => `<path d="M${x + w * 0.72} ${y - roof * 0.95}h14v${roof}h-14z"/>`,
  tank: (x, w, y) => `<path d="M${x + 16} ${y - 22}h34l-4 22h-26z"/>`,
  antenna: (x, w, y, roof) => `<path d="M${x + w / 2 - 1.5} ${y - roof - 24}h3v28h-3zM${x + w / 2 - 13} ${y - roof - 22}h26v3h-26zM${x + w / 2 - 9} ${y - roof - 14}h18v3h-18z"/>`,
  line: (x, w, y) => `<path d="M${x + 8} ${y - 24}h3v24h-3zM${x + w - 11} ${y - 24}h3v24h-3zM${x + 8} ${y - 22}h${w - 16}v2h-${w - 16}zM${x + 24} ${y - 21}h16v13h-16zM${x + 50} ${y - 21}h11v17h-11z"/>`,
  dish: (x, w, y) => `<path d="M${x + w - 40} ${y - 24}a17 17 0 0 0 24 18zM${x + w - 30} ${y - 12}h4v12h-4z"/>`,
  palm: (x, w) => `<path d="M${x + w / 2 - 3} 62h6l3 66h-12z"/><path d="M${x + w / 2} 64q-14-20-34-8 14-2 20 6-12 2-16 18 12-12 30-14 18 2 30 14-4-16-16-18 6-8 20-6-20-12-34 8z"/>`,
};

function draw(lit) {
  const floor = HIGH - GROUND;
  let [walls, windows, x] = ["", "", 0];
  for (let i = 0; x < 4000; i++) {
    const [w, wall, roof, top] = HOUSES[i % HOUSES.length];
    const y = floor - wall;
    if (wall) walls += `<path d="M${x} ${floor}V${y}${roof ? `L${x + w / 2} ${y - roof}L${x + w} ${y}` : `h${w}`}V${floor}z"/>`;
    walls += TOPS[top]?.(x, w, y, roof) ?? "";
    const panes = wall ? Math.floor((w - 20) / 32) : 0;
    const first = x + (w - (panes * 32 - 14)) / 2;
    for (let k = 0; k < panes; k++) windows += `<path d="M${first + k * 32} ${y + 12}h18v20h-18z"/>`;
    x += w + 10;
  }
  const ground = `<path d="M0 ${floor}H4000V${HIGH}H0z"/>`;
  return `<svg viewBox="0 0 4000 ${HIGH}" preserveAspectRatio="xMinYMax slice">${lit ? "" : `<g class="walls">${walls}${ground}</g>`}<g class="${lit ? "lit" : "dark"}">${windows}</g></svg>`;
}

// monta a rua e devolve quem acende as janelas até a fração dada
export function street(node) {
  node.innerHTML = `${draw(false)}<div><div>${draw(true)}</div></div>`;
  const sheet = node.lastChild;
  const ink = sheet.firstChild;
  let last = "";
  return (part) => {
    const wide = node.clientWidth;
    const x = Math.round(wide * Math.min(1, Math.max(0, part || 0)));
    if (`${x}/${wide}` === last) return;
    last = `${x}/${wide}`;
    reveal(sheet, ink, x, wide);
  };
}

// ruas paradas das outras telas: data-rua diz até onde as janelas estão acesas
for (const node of document.querySelectorAll("[data-rua]")) {
  const light = street(node);
  new ResizeObserver(() => light(Number(node.dataset.rua))).observe(node);
}
