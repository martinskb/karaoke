import { test } from "node:test";
import assert from "node:assert/strict";
import { latencyFrom } from "../web/mic.js";

const beeps = [1, 2, 3, 4, 5, 6];
const late = beeps.map((b) => b + 0.2);
const near = (got) => assert.ok(Math.abs(got - 0.2) < 1e-9, `${got}`);

test("atraso é a mediana entre bipe e ataque", () => {
  near(latencyFrom(beeps, late));
  near(latencyFrom(beeps, late.filter((_, i) => i !== 2))); // um perdido
  near(latencyFrom(beeps, [0.2, ...late, 3.7])); // espúrios
});

test("com menos de 3 pares não calibra", () => {
  assert.equal(latencyFrom(beeps, [1.2, 2.2]), null);
});
