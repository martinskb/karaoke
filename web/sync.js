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

// O refrão: duas frases seguidas que voltam iguais mais tarde. Devolve as frases dele e onde cada volta começa.
export function chorus(lines) {
  const plain = lines.map(({ text }) => text.toLowerCase().replace(/\([^)]*\)/g, "").replace(/[^\p{L}\p{N} ]/gu, "").trim());
  const pair = (i) => `${plain[i]}|${plain[i + 1]}`;
  const times = new Map();
  for (let i = 0; i < lines.length - 1; i++) times.set(pair(i), (times.get(pair(i)) ?? 0) + 1);
  const inside = new Set();
  for (let i = 0; i < lines.length - 1; i++) {
    if (plain[i] !== plain[i + 1] && times.get(pair(i)) > 1) inside.add(i).add(i + 1);
  }
  return { inside, starts: new Set([...inside].filter((i) => !inside.has(i - 1))) };
}

// O refrão acabou de entrar? Frases que começam juntas pulam a primeira: vale qualquer começo entre a última e esta.
export const entered = ({ inside, starts }, last, line) => inside.has(line) && [...starts].some((i) => i > last && i <= line);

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
// sai quando ela termina e, no fim, enche o resto da tela.
export function rowKeys(parts, wide) {
  const keys = [[parts[0].start - 0.18, 0]];
  const add = (t, x) => keys.push([Math.max(t, keys.at(-1)[0]), Math.max(x, keys.at(-1)[1])]);
  for (const { start, end, left, right } of parts) {
    add(start, left);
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

const node = (tag, className = "") => Object.assign(document.createElement(tag), { className });

// Monta a letra toda uma vez: mede onde o navegador quebrou cada frase e dá uma faixa a cada linha.
// Medir tudo junto e só depois mexer na página: uma conta de layout, não uma por frase.
function build(box, lines) {
  const list = node("ol", "measure");
  const items = lines.map((item) => {
    const li = node("li");
    const words = item.words.length ? item.words : spread(item);
    const spans = words.map((word) => Object.assign(node("span"), { textContent: word.text }));
    const color = colorAt(item.singers);
    if (color) li.style.setProperty("--c", color);
    li.append(...spans);
    list.append(li);
    return { li, words, spans };
  });
  box.replaceChildren(list);
  const measure = ({ spans }) => spans.map((s) => ({ top: s.offsetTop, left: s.offsetLeft, right: s.offsetLeft + s.offsetWidth }));
  const rowsOf = (places) => new Set(places.map((p) => p.top)).size;
  let places = items.map(measure);
  const long = items.filter((_, i) => rowsOf(places[i]) > 2); // frase muito comprida: letra menor
  if (long.length) {
    for (const { li } of long) li.classList.add("long");
    places = items.map(measure);
  }
  const wide = box.clientWidth;
  box.rows = items.map(({ li, words, spans }, i) => {
    const rows = [];
    spans.forEach((span, k) => {
      const place = places[i][k];
      if (rows.at(-1)?.top !== place.top) rows.push({ top: place.top, spans: [], parts: [] });
      rows.at(-1).spans.push(span);
      rows.at(-1).parts.push({ ...words[k], ...place });
    });
    return rows.map(({ spans: inside, parts }) => {
      const row = node("div", "fx");
      const bar = node("i", "bar");
      row.append(node("i", "base"), bar, ...inside);
      li.append(row);
      return { bar, wide, keys: rowKeys(parts, wide), x: null };
    });
  });
  list.className = "";
  box.items = items.map(({ li }) => li);
  box.tops = box.items.map((li) => li.offsetTop);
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

// chamado a cada quadro: a borda da cor anda, só com transform
export function sweep(rows, t) {
  for (const row of rows) {
    const x = Math.round((edge(row.keys, t) / row.wide) * 2000) / 2000;
    if (x === row.x) continue;
    row.x = x;
    row.bar.style.transform = `scaleX(${x})`;
  }
}

// chamado a cada quadro: clareia a frase que está para entrar
export function approach(box, next, seconds) {
  const li = box.items?.[next];
  if (!li) return;
  const light = nearness(seconds)?.toFixed(2) ?? "";
  if (li.style.opacity !== light) li.style.opacity = light;
}
