import { test } from "node:test";
import assert from "node:assert/strict";
import { curve } from "../web/lane.js";

test("a curva não tem buracos nem degraus, e sabe onde há canto", () => {
  const midi = [null, 60, 60, null, 60, ...Array(20).fill(null), 67, 67, null];
  const { notes, sung } = curve({ hop: 0.05, midi });
  assert.equal(notes.length, midi.length);
  assert.ok(notes.every((n, i) => n >= 60 && n <= 67 && (i === 0 || Math.abs(n - notes[i - 1]) < 1)));
  assert.deepEqual([sung[3], sung[10], sung[25]], [true, false, true]);
  assert.equal(curve({ hop: 0.05, midi: [null, null] }).notes.length, 2);
});
