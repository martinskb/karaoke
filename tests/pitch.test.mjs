import { test } from "node:test";
import assert from "node:assert/strict";
import { detectPitch } from "../web/pitch.js";

const RATE = 48000;
const wave = (...partials) => Float32Array.from({ length: 2048 }, (_, i) =>
  partials.reduce((sum, [hz, amp]) => sum + amp * Math.sin((2 * Math.PI * hz * i) / RATE), 0));
const near = (got, want) => assert.ok(got !== null && Math.abs(got - want) < 0.1, `${got} != ${want}`);

test("acha Lá 440 e Lá 110", () => {
  near(detectPitch(wave([440, 0.5]), RATE), 69);
  near(detectPitch(wave([110, 0.5]), RATE), 45);
});

test("harmônico mais forte não engana", () => {
  near(detectPitch(wave([220, 0.2], [440, 0.5]), RATE), 57);
});

test("silêncio e ruído não têm nota", () => {
  assert.equal(detectPitch(new Float32Array(2048), RATE), null);
  let seed = 1;
  const noise = Float32Array.from({ length: 2048 }, () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5);
  assert.equal(detectPitch(noise, RATE), null);
});
