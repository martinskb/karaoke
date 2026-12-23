import { test } from "node:test";
import assert from "node:assert/strict";
import { KEYS, PRESETS, load, presetOf, save } from "../web/settings.js";

const storage = (value = null) => ({ value, getItem() { return this.value; }, setItem(_, v) { this.value = v; } });

const START = { ...PRESETS.treino, sincronia: false, trecho: false };

test("padrão é quase tudo, sem as ferramentas de treino; só cantar deixa contagem, próxima e capa", () => {
  assert.deepEqual(load(storage()), START);
  assert.deepEqual(KEYS.filter((k) => PRESETS.cantar[k]), ["contagem", "proxima", "capa"]);
  assert.ok(KEYS.every((k) => PRESETS.treino[k]));
});

test("a escolha fica salva e diz qual atalho é", () => {
  const s = storage();
  save(s, { ...PRESETS.treino, nota: false });
  assert.equal(load(s).nota, false);
  assert.equal(presetOf(load(s)), null);
  assert.equal(presetOf(PRESETS.cantar), "cantar");
});

test("conteúdo estragado volta ao padrão", () => {
  for (const bad of ["{", "null", "[1]", '{"nota":"sim","x":1}']) assert.deepEqual(load(storage(bad)), START);
});
