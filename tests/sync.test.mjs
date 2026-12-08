import { test } from "node:test";
import assert from "node:assert/strict";
import { activeAt, fill, shiftFrom } from "../web/sync.js";

const line = (start) => ({ text: "x", start, end: start + 2, words: [{ text: "x", start, end: start + 1 }] });

test("offset atrasa a ativação", () => {
  const timing = { offset: 2, lines: [line(10)] };
  assert.deepEqual(activeAt(timing, 11), { line: -1, word: -1 });
  assert.deepEqual(activeAt(timing, 12), { line: 0, word: 0 });
});

test("shiftFrom move a linha clicada e as seguintes", () => {
  const out = shiftFrom([line(0), line(10), line(20)], 1, 13);
  assert.equal(out[0].start, 0);
  assert.deepEqual([out[1].start, out[1].words[0].start, out[2].start, out[2].words[0].start], [13, 13, 23, 23]);
});

test("shiftFrom na primeira move tudo; para trás encurta a anterior", () => {
  assert.deepEqual(shiftFrom([line(5), line(10)], 0, 6).map((l) => l.start), [6, 11]);
  assert.equal(shiftFrom([line(5), line(10)], 1, 6)[0].end, 6);
});

test("fill enche a palavra ao longo da duração dela", () => {
  const word = { start: 10, end: 12 };
  assert.deepEqual([9, 10, 11, 12, 15].map((t) => fill(word, t)), [0, 0, 0.5, 1, 1]);
  assert.equal(fill({ start: 10, end: 10 }, 10), 1);
});
