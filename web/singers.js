// Quem canta cada frase: um número por cantor, o mesmo no editor, no PC e na TV.
export const SINGERS = [
  { name: "azul", color: "#4da3ff" },
  { name: "vermelho", color: "#ff5c6c" },
  { name: "verde", color: "#4fdc84" },
  { name: "amarelo", color: "#ffd23f" },
  { name: "roxo", color: "#b57bff" },
  { name: "laranja", color: "#ff9a3c" },
];

// Cor numa posição da frase (0 = começo, 1 = fim): um cantor pinta tudo, vários viram degradê.
export function colorAt(singers, t) {
  // var(--singer-N) deixa a TV trocar as cores pela capa; sem ela vale a cor fixa
  const colors = (singers ?? []).filter((i) => SINGERS[i]).map((i) => `var(--singer-${i}, ${SINGERS[i].color})`);
  if (colors.length < 2) return colors[0] ?? null;
  const at = Math.min(1, Math.max(0, t)) * (colors.length - 1);
  const i = Math.floor(at);
  if (i >= colors.length - 1) return colors.at(-1);
  const share = at - i;
  return share === 0 ? colors[i] : `color-mix(in srgb, ${colors[i]} ${Math.round((1 - share) * 100)}%, ${colors[i + 1]})`;
}

// a parte ainda não cantada: a mesma cor, mais apagada, para o cantado se destacar
export const tint = (color) => `color-mix(in srgb, ${color} 42%, var(--tint-mix, #9aa1b1))`;
