import { colorAt, tint } from "./singers.js";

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

// Letra rolando: a frase cantada sobe para o lugar e a próxima aparece abaixo.
// O texto é montado uma vez só; trocar de frase muda apenas classes.
// Devolve [span, palavra] da frase cantada, para o preenchimento.
export function rollLines(box, lines, line, next) {
  if (box.lines !== lines) { // música nova ou tempos remarcados
    const list = document.createElement("ol");
    box.spans = lines.map((item) => {
      const li = document.createElement("li");
      const words = item.words.length ? item.words : [item];
      const color = colorAt(item.singers);
      const spans = words.map((word) => {
        const span = Object.assign(document.createElement("span"), { textContent: word.text });
        if (color) {
          span.style.setProperty("--c", color);
          span.style.setProperty("--t", tint(color));
        }
        return [span, word];
      });
      li.append(...spans.map(([span]) => span));
      list.append(li);
      return spans;
    });
    box.replaceChildren(list);
    box.lines = lines;
  }
  const list = box.firstChild;
  [...list.children].forEach((li, i) => {
    li.className = i === line ? "on" : i < next ? "done" : i === next ? "next" : "later";
    li.style.opacity = "";
  });
  const focus = list.children[line >= 0 ? line : Math.min(next, lines.length - 1)];
  list.style.transform = `translateY(${-(focus?.offsetTop ?? 0)}px)`;
  return box.spans[line] ?? [];
}

// chamado a cada quadro: clareia a frase que está para entrar
export function approach(box, next, seconds) {
  const li = box.firstChild?.children[next];
  if (li) li.style.opacity = nearness(seconds) ?? "";
}
