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
