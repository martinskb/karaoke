// Melodia quadro a quadro -> notas desenháveis.
export function toNotes({ hop, midi }) {
  // 1) trechos contínuos de voz, cortando só em salto de nota de verdade (a média curta absorve o vibrato)
  const runs = [];
  let run = null;
  midi.forEach((value, i) => {
    if (value === null) return (run = null);
    const recent = run && run.values.slice(-8);
    if (run && Math.abs(value - recent.reduce((a, b) => a + b) / recent.length) > 1.6) run = null;
    if (!run) runs.push((run = { first: i, end: i, values: [] }));
    run.end = i + 1;
    run.values.push(value);
  });
  // 2) emenda respiros curtos na mesma altura
  const median = (values) => [...values].sort((a, b) => a - b)[values.length >> 1];
  const merged = [];
  for (const next of runs) {
    const last = merged.at(-1);
    if (last && (next.first - last.end) * hop <= 0.12 && Math.abs(median(next.values) - median(last.values)) <= 1) {
      last.end = next.end;
      last.values.push(...next.values);
    } else merged.push(next);
  }
  return merged
    .filter((r) => (r.end - r.first) * hop >= 0.1)
    .map((r) => ({ start: r.first * hop, end: r.end * hop, note: median(r.values) }));
}

// Para onde ajustar a voz, dado o erro recente em semitons.
export function advice(offsets) {
  if (!offsets.length) return null;
  const off = [...offsets].sort((a, b) => a - b)[offsets.length >> 1];
  const text = Math.abs(off) <= 1 ? "no tom" : off < 0 ? "▲ sobe um pouco" : "▼ desce um pouco";
  return { off, text };
}
