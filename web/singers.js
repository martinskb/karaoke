// Quem canta cada frase: um número por cantor, o mesmo no editor, no PC e na TV.
export const SINGERS = [
  { name: "cor 1", color: "#4da3ff" },
  { name: "cor 2", color: "#ff5c6c" },
  { name: "cor 3", color: "#4fdc84" },
]; // as cores de verdade vêm da capa (--singer-N, ver singerHues em palette.js); estas valem sem capa

// Cor da frase ("singer" para fundo, "ink" para letra): um cantor pinta tudo; vários viram uma mistura única, com a mesma parte de cada um.
export function colorAt(singers, kind = "singer") {
  // var(--singer-N) deixa a TV trocar as cores pela capa; sem ela vale a cor fixa
  const colors = (singers ?? []).filter((i) => SINGERS[i]).map((i) => `var(--${kind}-${i}, ${SINGERS[i].color})`);
  const space = kind === "ink" ? "hsl" : "srgb"; // letra: mistura no matiz, senão duas cores opostas viram cinza
  return colors.slice(1).reduce((mix, color, k) => `color-mix(in ${space}, ${mix}, ${color} ${Math.round(100 / (k + 2))}%)`, colors[0] ?? null);
}
