import { test } from "node:test";
import assert from "node:assert/strict";
import { advice, toNotes } from "../web/notes.js";

test("quadros vizinhos viram uma nota; salto e silêncio separam; blips somem", () => {
  const midi = [null, 60, 60.2, 59.8, 60, 60.1, 60, 64, 64, 64, 64, 64, 64, null, null, null, null, null, null, 62, null];
  const got = toNotes({ hop: 0.02, midi }).map((n) => [+n.start.toFixed(2), +n.end.toFixed(2), Math.round(n.note)]);
  assert.deepEqual(got, [[0.02, 0.14, 60], [0.14, 0.26, 64]]);
});

test("ponteiro usa a mediana e ignora um pico", () => {
  assert.equal(advice([0.2, 0.1, 5, -0.2, 0]).text, "no tom");
  assert.equal(advice([-2, -1.8, -2.2]).text, "▲ sobe um pouco");
  assert.equal(advice([1.5, 1.8]).text, "▼ desce um pouco");
  assert.equal(advice([]), null);
});

test("vibrato e respiro curto continuam na mesma nota", () => {
  const vibrato = Array.from({ length: 50 }, (_, i) => 60 + 0.9 * Math.sin(i / 1.6));
  vibrato.splice(24, 3, null, null, null);
  const got = toNotes({ hop: 0.02, midi: vibrato });
  assert.equal(got.length, 1);
  assert.equal(Math.round(got[0].note), 60);
});
