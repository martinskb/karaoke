export const distance = (sung, ref) => ((((sung - ref + 6) % 12) + 12) % 12) - 6;

export function createScore({ hop, midi }) {
  const hits = new Map(); // quadro -> 0, 0.5 ou 1
  return {
    add(t, sung) {
      const frame = Math.floor(t / hop);
      const ref = midi[frame];
      if (ref == null) return;
      // vale a melhor leitura do quadro (uma falha da leitura não apaga um acerto) e a nota de um quadro
      // antes ou depois, que cobre a diferença de relógio entre voz e música
      const near = [midi[frame - 1], ref, midi[frame + 1]].filter((r) => r != null);
      const off = sung == null ? Infinity : Math.min(...near.map((r) => Math.abs(distance(sung, r))));
      hits.set(frame, Math.max(hits.get(frame) ?? 0, off <= 1 ? 1 : off <= 2 ? 0.5 : 0));
    },
    total(from = 0, to = Infinity) {
      let sum = 0;
      let count = 0;
      for (const [frame, hit] of hits) {
        if (frame * hop < from || frame * hop >= to) continue;
        sum += hit;
        count++;
      }
      return count ? Math.round((100 * sum) / count) : null;
    },
    hit: (frame) => hits.get(frame) ?? 0,
    reset: () => hits.clear(),
  };
}
