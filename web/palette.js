// Duas cores de destaque tiradas da capa, sempre claras para ler sobre fundo escuro.
export function palette(rgba) {
  const buckets = Array.from({ length: 24 }, () => ({ weight: 0, x: 0, y: 0 }));
  for (let i = 0; i < rgba.length; i += 4) {
    const [r, g, b] = [rgba[i] / 255, rgba[i + 1] / 255, rgba[i + 2] / 255];
    const max = Math.max(r, g, b);
    const chroma = max - Math.min(r, g, b);
    if (chroma < 0.25) continue; // cinza, preto e branco não viram destaque
    const sector = max === r ? ((g - b) / chroma + 6) % 6 : max === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
    const angle = (sector * Math.PI) / 3;
    const bucket = buckets[Math.floor(sector * 4) % 24];
    bucket.weight += chroma;
    bucket.x += chroma * Math.cos(angle);
    bucket.y += chroma * Math.sin(angle);
  }
  const hueOf = (b) => Math.round((Math.atan2(b.y, b.x) * 180) / Math.PI + 360) % 360;
  const ranked = buckets.filter((b) => b.weight > 0).sort((a, b) => b.weight - a.weight).map(hueOf);
  if (!ranked.length) return null;
  const [first] = ranked;
  const apart = (h) => Math.min(Math.abs(h - first), 360 - Math.abs(h - first)) >= 40;
  const second = ranked.find(apart) ?? (first + 40) % 360;
  return { accent: `hsl(${first} 95% 65%)`, accent2: `hsl(${second} 95% 68%)`, hues: singerHues(ranked) };
}

// Seis matizes para os cantores: partem da capa (até 2 dominantes, bem afastados) e o resto
// entra sempre no ponto mais distante dos já escolhidos, então o 1º, o 2º e o 3º cantor já saem bem diferentes.
export function singerHues(ranked = []) {
  const gap = (a, b) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));
  const chosen = [];
  for (const h of ranked) if (chosen.length < 2 && chosen.every((c) => gap(c, h) >= 70)) chosen.push(h);
  if (!chosen.length) chosen.push(168);
  while (chosen.length < 6) {
    let best = 0, far = -1;
    for (let h = 0; h < 360; h += 5) {
      const d = Math.min(...chosen.map((c) => gap(c, h)));
      if (d > far) { far = d; best = h; }
    }
    chosen.push(best);
  }
  return chosen;
}

export function paletteFrom(url) {
  return new Promise((resolve) => {
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onerror = () => resolve(null);
    image.onload = () => {
      const g = new OffscreenCanvas(32, 32).getContext("2d");
      g.drawImage(image, 0, 0, 32, 32);
      resolve(palette(g.getImageData(0, 0, 32, 32).data));
    };
    image.src = url;
  });
}
