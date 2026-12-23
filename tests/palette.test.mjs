import { singerHues } from "../web/palette.js";
import { test } from "node:test";
import assert from "node:assert/strict";
import { palette, bandLight, brightness } from "../web/palette.js";

const pixels = (...colors) => new Uint8ClampedArray(colors.flatMap(([n, r, g, b]) => Array(n).fill([r, g, b, 255]).flat()));
const hue = (css) => +css.match(/hsl\((\d+)/)[1];

test("pega as duas cores fortes da capa, claras o bastante para ler", () => {
  const { accent, accent2 } = palette(pixels([60, 200, 20, 20], [30, 20, 40, 200], [200, 10, 10, 10]));
  assert.ok(hue(accent) < 15 || hue(accent) > 345, accent);
  assert.ok(Math.abs(hue(accent2) - 233) < 15, accent2);
  assert.match(accent, /6\d%\)$/);
});

test("capa sem cor não define paleta", () => {
  assert.equal(palette(pixels([100, 128, 128, 128], [50, 0, 0, 0])), null);
});

test("três cantores: as cores da capa, distintas entre si", () => {
  const gap = (a, b) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));
  for (const ranked of [[], [120], [10, 20, 200], [300, 100, 40, 200]]) {
    const hues = singerHues(ranked);
    assert.equal(hues.length, 3);
    for (let i = 0; i < 3; i++) for (let j = i + 1; j < 3; j++) assert.ok(gap(hues[i], hues[j]) >= 50, `${ranked} ${i}/${j}`);
  }
  assert.deepEqual(singerHues([300, 100, 40]).slice(0, 3), [300, 100, 40]); // capa colorida: usa as dela
});

test("a faixa de qualquer cor deixa a letra branca legível", () => {
  for (let h = 0; h < 360; h += 5) assert.ok(0.92 / (brightness(h, 0.62, bandLight(h) / 100) + 0.05) >= 4.5, `matiz ${h}`);
});
