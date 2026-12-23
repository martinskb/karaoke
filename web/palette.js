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

// Três matizes para os cantores: as cores principais da capa (bem afastadas entre si); se a capa
// tiver menos que três, o que falta entra sempre no ponto mais distante dos já escolhidos.
export function singerHues(ranked = []) {
  const gap = (a, b) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));
  const chosen = [];
  for (const h of ranked) if (chosen.length < 3 && chosen.every((c) => gap(c, h) >= 50)) chosen.push(h);
  if (!chosen.length) chosen.push(168);
  while (chosen.length < 3) {
    let best = 0, far = -1;
    for (let h = 0; h < 360; h += 5) {
      const d = Math.min(...chosen.map((c) => gap(c, h)));
      if (d > far) { far = d; best = h; }
    }
    chosen.push(best);
  }
  return chosen;
}

// Quanto a cor pode clarear e ainda deixar o branco da letra legível em cima (contraste 4,5).
const linear = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
export function brightness(h, s, l) {
  const channel = (n) => {
    const k = (n + h / 30) % 12;
    return linear(l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1)));
  };
  return 0.2126 * channel(0) + 0.7152 * channel(8) + 0.0722 * channel(4);
}
export function bandLight(h) {
  let l = 54;
  while (l > 20 && 0.92 / (brightness(h, 0.62, l / 100) + 0.05) < 4.5) l -= 1;
  return l;
}

// cores: os três tons escolhidos à mão para a música; sem eles, valem os da capa
export async function paletteFrom(url, cores) {
  const found = url ? await fromImage(url) : null;
  return cores ? { ...found, hues: cores } : found;
}

function fromImage(url) {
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
