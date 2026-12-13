import { test } from "node:test";
import assert from "node:assert/strict";
import { activeAt, cue, leadIn, fill, shiftFrom, nearness } from "../web/sync.js";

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

const song = { offset: 0, lines: [{ start: 10, end: 12, words: [] }, { start: 12.5, end: 14, words: [] }, { start: 30, end: 33, words: [] }] };

test("na introdução conta 3, 2, 1 até a primeira linha", () => {
  assert.deepEqual(cue(song, 2), { line: -1, next: 0, count: null });
  assert.deepEqual([7.2, 8.5, 9.5].map((t) => cue(song, t).count), [3, 2, 1]);
});

test("entre linhas coladas não conta; a linha fica até a próxima", () => {
  assert.deepEqual(cue(song, 12.3), { line: 0, next: 1, count: null });
});

test("num solo a linha sai e a próxima ganha contagem", () => {
  assert.deepEqual(cue(song, 14.3), { line: 1, next: 2, count: null });
  assert.deepEqual(cue(song, 20), { line: -1, next: 2, count: null });
  assert.deepEqual(cue(song, 28), { line: -1, next: 2, count: 2 });
  assert.deepEqual(cue({ ...song, offset: 1 }, 29), { line: -1, next: 2, count: 2 });
});

test("música que começa cantando pede espera; com introdução, não", () => {
  const line = (start) => ({ text: "a", start, end: start + 1, words: [] });
  assert.equal(leadIn({ offset: 0, lines: [line(0.6)] }), 3);
  assert.equal(leadIn({ offset: 5, lines: [line(0.6)] }), 0);
  assert.equal(leadIn({ offset: 0, lines: [] }), 0);
  // a contagem já foi feita antes de a música começar
  assert.equal(cue({ offset: 0, lines: [line(0.6)] }, 0.2).count, null);
});

test("a próxima frase só clareia perto da hora de entrar", () => {
  assert.equal(nearness(5), null);
  assert.equal(nearness(-0.1), null);
  assert.ok(nearness(0.2) > nearness(1.5) && nearness(1.5) > 0.45);
});
