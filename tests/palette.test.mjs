import { test } from "node:test";
import assert from "node:assert/strict";
import { palette } from "../web/palette.js";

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
