import { test } from "node:test";
import assert from "node:assert/strict";
import { createScore, distance } from "../web/score.js";

const melody = { hop: 0.02, midi: [60, 60, null, 64] };
const sing = (change) => {
  const score = createScore(melody);
  melody.midi.forEach((ref, i) => score.add(i * 0.02 + 0.01, change(ref)));
  return score.total();
};

test("referência, silêncio, 3 semitons fora e uma oitava abaixo", () => {
  assert.equal(sing((ref) => ref), 100);
  assert.equal(sing(() => null), 0);
  assert.equal(sing((ref) => ref && ref + 3), 0);
  assert.equal(sing((ref) => ref && ref - 12), 100);
  assert.equal(sing((ref) => ref && ref + 1.5), 50);
});

test("sem voz no original não conta", () => {
  const score = createScore(melody);
  score.add(0.05, 60);
  assert.equal(score.total(), null);
});

test("a melhor leitura do quadro vale (uma falha não apaga o acerto); total por intervalo; reset", () => {
  const score = createScore(melody);
  score.add(0.01, 60);
  score.add(0.01, null);
  score.add(0.07, null);
  assert.equal(score.total(0, 0.04), 100);
  assert.equal(score.total(), 50);
  score.reset();
  assert.equal(score.total(), null);
});

test("distance ignora a oitava", () => {
  assert.equal(distance(71.5, 60), -0.5);
  assert.equal(distance(48, 60), 0);
});
