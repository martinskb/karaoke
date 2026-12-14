import { test } from "node:test";
import assert from "node:assert/strict";
import { SINGERS, colorAt } from "../web/singers.js";

test("sem cantor não pinta; um cantor pinta a frase toda", () => {
  assert.equal(colorAt(undefined), null);
  assert.equal(colorAt([]), null);
  assert.equal(colorAt([1]), `var(--singer-1, ${SINGERS[1].color})`);
});

test("vários cantores viram uma mistura só, com a mesma parte de cada um", () => {
  const a = `var(--singer-0, ${SINGERS[0].color})`, b = `var(--singer-1, ${SINGERS[1].color})`, c = `var(--singer-2, ${SINGERS[2].color})`;
  assert.equal(colorAt([0, 1]), `color-mix(in srgb, ${a}, ${b} 50%)`);
  assert.equal(colorAt([0, 1, 2]), `color-mix(in srgb, color-mix(in srgb, ${a}, ${b} 50%), ${c} 33%)`);
  assert.equal(colorAt([9, 0]), a); // número fora da lista é ignorado
});
