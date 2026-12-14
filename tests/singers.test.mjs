import { test } from "node:test";
import assert from "node:assert/strict";
import { SINGERS, colorAt } from "../web/singers.js";

test("sem cantor não pinta; um cantor pinta a frase toda", () => {
  assert.equal(colorAt(undefined, 0.5), null);
  assert.equal(colorAt([], 0.5), null);
  assert.match(colorAt([1], 0), /var\(--singer-1, #ff5c6c\)/);
  assert.match(colorAt([1], 1), /var\(--singer-1/);
});

test("vários cantores viram degradê do começo ao fim da frase", () => {
  assert.equal(colorAt([0, 1], 0), `var(--singer-0, ${SINGERS[0].color})`);
  assert.equal(colorAt([0, 1], 1), `var(--singer-1, ${SINGERS[1].color})`);
  assert.match(colorAt([0, 1], 0.25), /color-mix.*75%/);
  assert.equal(colorAt([0, 1, 2], 0.5), `var(--singer-1, ${SINGERS[1].color})`);
  assert.equal(colorAt([9, 0], 0.5), `var(--singer-0, ${SINGERS[0].color})`); // número fora da lista é ignorado
});
