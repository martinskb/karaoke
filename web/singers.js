// Quem canta cada frase: um número por cantor, o mesmo no editor, no PC e na TV.
export const SINGERS = [
  { name: "cor 1", color: "#4da3ff" },
  { name: "cor 2", color: "#ff5c6c" },
  { name: "cor 3", color: "#4fdc84" },
]; // as cores de verdade vêm da capa (--singer-N, ver singerHues em palette.js); estas valem sem capa

// Cor da frase: um cantor pinta tudo; vários viram uma mistura única, com a mesma parte de cada um.
export function colorAt(singers) {
  // var(--singer-N) deixa a TV trocar as cores pela capa; sem ela vale a cor fixa
  const colors = (singers ?? []).filter((i) => SINGERS[i]).map((i) => `var(--singer-${i}, ${SINGERS[i].color})`);
  return colors.slice(1).reduce((mix, color, k) => `color-mix(in srgb, ${mix}, ${color} ${Math.round(100 / (k + 2))}%)`, colors[0] ?? null);
}

// a parte ainda não cantada: a mesma cor, mais apagada, para o cantado se destacar
export const tint = (color) => `color-mix(in srgb, ${color} 42%, var(--tint-mix, #9aa1b1))`;
