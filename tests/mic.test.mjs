import { test } from "node:test";
import assert from "node:assert/strict";
import { calibrate, latencyFrom, noiseGate } from "../web/mic.js";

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

test("sair no meio da calibração não deixa ela presa", async () => {
  globalThis.OscillatorNode = class { connect(node) { return node; } start() {} stop() {} };
  globalThis.GainNode = class { connect() {} };
  const context = { currentTime: 0, state: "closed", resume: async () => {} };
  assert.equal(await calibrate(context, { level: () => 0 }), null);
});

test("o volume mínimo segue o ruído da sala, sem passar dos limites", () => {
  const room = { floor: 0.003 };
  for (let i = 0; i < 50; i++) noiseGate(room, 0.0004); // sala bem quieta
  assert.equal(noiseGate(room, 0.0004), 0.0015); // piso: não fica sensível demais
  for (let i = 0; i < 20000; i++) noiseGate(room, 0.5); // cantando alto sem parar
  assert.equal(noiseGate(room, 0.5), 0.02); // teto: não ensurdece
});
