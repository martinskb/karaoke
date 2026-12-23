import { colorAt } from "./singers.js";

const last = (items, t) => items.findLastIndex((x) => x.start <= t);

export function activeAt(timing, t) {
  const now = t - timing.offset;
  const line = last(timing.lines, now);
  return { line, word: line < 0 ? -1 : last(timing.lines[line].words, now) };
}

export function shiftFrom(lines, i, newStart) {
  const delta = newStart - lines[i].start;
  const move = (x) => ({ ...x, start: x.start + delta, end: x.end + delta });
  return lines.map((l, n) => {
    if (n >= i) return { ...move(l), words: l.words.map(move) };
    if (n === i - 1 && l.end > newStart) return { ...l, end: newStart };
    return l;
  });
}

// fração já cantada de uma palavra (ou linha), de 0 a 1
export function fill({ start, end }, t) {
  if (end <= start) return t >= start ? 1 : 0;
  return Math.min(1, Math.max(0, (t - start) / (end - start)));
}

// segundos de contagem antes do som, para música que já começa cantando
export const leadIn = ({ lines, offset }) => (lines.length && lines[0].start + offset < 3 ? 3 : 0);

// O que mostrar agora: a linha cantada, a próxima e a contagem antes de uma entrada.
export function cue(timing, t) {
  const now = t - timing.offset;
  const { line } = activeAt(timing, t);
  const current = timing.lines[line];
  const next = timing.lines[line + 1];
  const pause = next && next.start - (current?.end ?? 0) >= 4; // introdução ou solo
  if (line >= 0 && !(pause && now > current.end + 0.6)) return { line, next: line + 1, count: null };
  const left = next ? next.start - now : Infinity;
  // com a primeira linha logo no começo, quem conta é a espera antes do play
  return { line: -1, next: line + 1, count: left <= 3 && next.start + timing.offset >= 3 ? Math.ceil(left) : null };
}

// a próxima frase vai clareando nos 2,5 s antes de entrar, até chegar na força total da que está cantando
export const nearness = (left) => (left >= 2.5 || left < 0 ? null : 0.5 + 0.5 * (1 - left / 2.5));

// ---------- a letra em faixas ----------

// frase sem tempo por palavra: reparte o tempo pelo tamanho de cada pedaço
export function spread({ text, start, end }) {
  const parts = text.match(/[\u3040-\u30ff\u3400-\u9fff]|[^\s\u3040-\u30ff\u3400-\u9fff]+\s*/g) ?? [text];
  const size = parts.reduce((n, p) => n + p.length, 0) || 1;
  let at = start;
  return parts.map((part) => {
    const from = at;
    at += ((end - start) * part.length) / size;
    return { text: part, start: from, end: at };
  });
}

// Pontos [tempo, x] por onde a borda da cor passa numa linha: chega à palavra quando ela começa,
// sai quando ela termina e, no fim, enche o resto da tela. "fill" (ouvido na voz) diz quanto dela já foi cantado
// em instantes iguais: numa nota segurada a cor corre até a vogal e quase para.
export function rowKeys(parts, wide) {
  const keys = [[parts[0].start - 0.18, 0]];
  const add = (t, x) => keys.push([Math.max(t, keys.at(-1)[0]), Math.max(x, keys.at(-1)[1])]);
  for (const { start, end, left, right, fill = [] } of parts) {
    add(start, left);
    fill.forEach((part, i) => add(start + ((end - start) * (i + 1)) / (fill.length + 1), left + (right - left) * part));
    add(end, right);
  }
  add(parts.at(-1).end + 0.25, wide);
  return keys;
}

export function edge(keys, t) {
  const i = keys.findLastIndex(([at]) => at <= t);
  if (i < 0) return keys[0][1];
  if (i === keys.length - 1) return keys[i][1];
  const [[t0, x0], [t1, x1]] = [keys[i], keys[i + 1]];
  return x0 + ((x1 - x0) * (t - t0)) / (t1 - t0);
}

// Onde a casinha está: cai na primeira palavra e desliza na ponta da cor (para na pausa, anda devagar na nota segurada).
// x em pixels, y de 0 (pousada) a 1 (alto da queda); null quando a linha não é a da vez.
const DROP = 0.6;
export function ride(parts, keys, t) {
  const [first, last] = [parts[0], parts.at(-1)];
  if (t < first.start - DROP || t > last.end + 0.3) return null;
  return { x: Math.min(last.right, Math.max(first.left, edge(keys, t))), y: Math.max(0, (first.start - t) / DROP) ** 2 };
}

// Onde partir a frase e quanto encolher a letra. Primeiro tenta uma linha só; se encolheria demais,
// parte na vírgula ou no respiro de quem canta, sem deixar palavrinha pendurada nem linhas muito desiguais.
const SMALLEST = [0.7, 0.55]; // numa linha só; já partida (uma terceira linha empurraria a próxima frase para fora da TV)
export function breaks(parts, room) {
  const size = (from, to) => parts.slice(from, to).reduce((n, p) => n + p.size, 0);
  const rows = [[0, parts.length]];
  const widest = () => rows.reduce((a, b) => (size(...b) > size(...a) ? b : a));
  for (let row = widest(); size(...row) * SMALLEST[Math.min(1, rows.length - 1)] > room && row[1] - row[0] > 1; row = widest()) {
    const [from, to] = row;
    const cost = (k) => {
      const word = parts[k - 1].text.trim();
      const comma = /[,.;:!?)…]$/.test(word);
      const breath = Math.min(0.5, Math.max(0, parts[k].start - parts[k - 1].end));
      const dangling = !comma && /^[a-zà-ÿ']{1,3}$/i.test(word);
      return Math.abs(size(from, k) - size(k, to)) / size(from, to) - (comma ? 0.4 : 0) - breath + (dangling ? 0.2 : 0);
    };
    let best = from + 1;
    for (let k = best + 1; k < to; k++) if (cost(k) < cost(best)) best = k;
    rows.splice(rows.indexOf(row), 1, [from, best], [best, to]);
  }
  return { cuts: rows.slice(1).map(([from]) => from), scale: Math.min(1, room / size(...widest())) };
}

const node = (tag, className = "") => Object.assign(document.createElement(tag), { className });

// Monta a letra toda uma vez: mede as palavras, escolhe as linhas de cada frase e dá uma faixa a cada uma.
// Medir tudo junto e só depois mexer na página: uma conta de layout, não uma por frase.
function build(box, lines) {
  const list = node("ol", "measure");
  const items = lines.map((item) => {
    const li = node("li");
    const words = item.words.length ? item.words : spread(item);
    const spans = words.map((word) => Object.assign(node("span"), { textContent: word.text }));
    const color = colorAt(item.singers, "ink");
    if (color) li.style.setProperty("--c", color);
    li.append(...spans);
    list.append(li);
    return { li, words, spans };
  });
  // medidas em pixels inteiros: a letra branca e a colorida, em camadas separadas, caem no mesmo lugar
  const fit = (target, size) => {
    target.style.fontSize = `${size}px`;
    target.style.setProperty("--row", `${Math.round(size * 1.2)}px`);
    target.style.setProperty("--up", `${Math.round(size * 0.34)}px`);
  };
  const size = Math.round(parseFloat(getComputedStyle(box).fontSize));
  fit(list, size);
  box.replaceChildren(list);
  const measure = ({ spans }) => spans.map((s) => ({ top: s.offsetTop, left: s.offsetLeft, right: s.offsetLeft + s.offsetWidth }));
  const pad = items.length ? parseFloat(getComputedStyle(items[0].li).paddingLeft) : 0;
  const room = (box.clientWidth - 2 * pad) * 0.98; // folga do arredondamento da letra
  const plans = items.map((item) => {
    const places = measure(item);
    return breaks(item.words.map((word, k) => ({ ...word, size: places[k].right - places[k].left })), room);
  });
  items.forEach(({ li, spans }, i) => {
    if (plans[i].scale < 1) fit(li, Math.floor(size * plans[i].scale));
    for (const k of plans[i].cuts) spans[k].before(node("br"));
  });
  const places = items.map(measure);
  const wide = box.clientWidth;
  box.rows = items.map(({ li, words, spans }, i) => {
    const rows = [];
    spans.forEach((span, k) => {
      const place = places[i][k];
      if (rows.at(-1)?.top !== place.top) rows.push({ top: place.top, spans: [], parts: [] });
      rows.at(-1).spans.push(span);
      rows.at(-1).parts.push({ ...words[k], ...place });
    });
    // frase em duas linhas: a casinha troca de linha 0,25 s antes, para nunca haver duas
    const turn = (k) => rows[k].parts[0].start - 0.25;
    return rows.map(({ spans: inside, parts }, k) => {
      const row = node("div", "fx");
      const [plain, sung, ink, home] = [node("div", "plain"), node("div", "sung"), node("div", "ink"), node("i", "home")];
      ink.append(...inside.map((span) => span.cloneNode(true)));
      plain.append(...inside);
      sung.append(ink);
      sung.ariaHidden = "true";
      row.append(node("i", "base"), plain, sung, home);
      li.append(row);
      return { sung, ink, home, wide, parts, from: k ? turn(k) : -Infinity, until: rows[k + 1] ? turn(k + 1) : Infinity, keys: rowKeys(parts, wide), x: null, at: "" };
    });
  });
  for (const br of list.querySelectorAll("br")) br.remove();
  list.className = "";
  box.items = items.map(({ li }) => li);
  box.tops = box.items.map((li) => li.offsetTop - box.items[0].offsetTop); // a folga de cima fica, é de onde a casinha cai
  Object.assign(box, { lines, wide });
}

// Põe a frase cantada no lugar e a próxima abaixo. Devolve as linhas dela, para a cor andar (sweep).
export function rollLines(box, lines, line, next) {
  if (box.lines !== lines || box.wide !== box.clientWidth) build(box, lines); // música nova, tempos remarcados ou janela mudou
  box.items.forEach((li, i) => {
    const place = i === line ? "on" : i < next ? "done" : i === next ? "next" : "later";
    if (li.dataset.at === place) return;
    li.dataset.at = place;
    li.style.opacity = "";
  });
  const focus = line >= 0 ? line : Math.min(next, lines.length - 1);
  box.firstChild.style.transform = `translate3d(0, ${-(box.tops[focus] ?? 0)}px, 0)`;
  return box.rows[line] ?? [];
}

// Mostra só os primeiros x pixels: a janela anda e o conteúdo volta o mesmo tanto, então ele parece parado.
export function reveal(sheet, ink, x, wide) {
  sheet.style.transform = `translate3d(${x - wide}px, 0, 0)`;
  ink.style.transform = `translate3d(${wide - x}px, 0, 0)`;
}

function bounce(row, t) {
  const spot = t >= row.from && t < row.until ? ride(row.parts, row.keys, t) : null;
  const at = spot ? `translate3d(${spot.x.toFixed(1)}px, ${(-0.3 * spot.y).toFixed(3)}em, 0)` : "";
  if (at === row.at) return;
  row.at = at;
  row.home.style.opacity = at ? 1 : 0;
  if (at) row.home.style.transform = at;
}

// chamado a cada quadro: a cor anda dentro das letras e a casinha vai na ponta dela, só com transform
export function sweep(rows, t) {
  const dots = globalThis.devicePixelRatio || 1;
  for (const row of rows) {
    bounce(row, t);
    const x = Math.round(edge(row.keys, t) * dots) / dots;
    if (x === row.x) continue;
    row.x = x;
    reveal(row.sung, row.ink, x, row.wide);
  }
}

// chamado a cada quadro: clareia a frase que está para entrar
export function approach(box, next, seconds) {
  const li = box.items?.[next];
  if (!li) return;
  const light = nearness(seconds)?.toFixed(2) ?? "";
  if (li.style.opacity !== light) li.style.opacity = light;
  for (const row of box.rows[next]) bounce(row, box.lines[next].start - seconds);
}
