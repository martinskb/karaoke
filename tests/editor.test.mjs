import { test } from "node:test";
import assert from "node:assert/strict";
import { rebuild, seconds } from "../web/editor.js";

const old = { text: "meu Cadillac", start: 10, end: 12, words: [
  { text: "meu", start: 10, end: 10.5, probability: 1 }, { text: " Cadillac", start: 10.5, end: 12, probability: 1 }] };

test("trocar uma palavra mantém a sincronia, e mover a frase leva as palavras junto", () => {
  const [line] = rebuild([{ start: 11, end: 13, text: "meu carango", old }]);
  assert.deepEqual(line.words.map((w) => [w.text, w.start, w.end]), [["meu", 11, 11.5], [" carango", 11.5, 13]]);
});

test("mudar a quantidade de palavras reparte o tempo; frase nova entra na ordem; vazia sai", () => {
  const lines = rebuild([
    { start: 10, end: 12, text: "meu velho carro", old },
    { start: 4, end: 6, text: "uma fala" },
    { start: 20, end: 21, text: "  " },
  ]);
  assert.deepEqual(lines.map((l) => l.text), ["uma fala", "meu velho carro"]);
  assert.equal(lines[1].words.length, 3);
  assert.ok(Math.abs(lines[1].words.at(-1).end - 12) < 1e-9);
});

test("mudar quando a frase sai estica as palavras junto", () => {
  const [line] = rebuild([{ start: 10, end: 14, text: "meu Cadillac", old }]);
  assert.equal(line.end, 14);
  assert.deepEqual(line.words.map((w) => [w.start, w.end]), [[10, 11], [11, 14]]);
});

test("lê o horário digitado", () => {
  assert.equal(seconds("1:23,4"), 83.4);
  assert.equal(seconds(" 7.5 "), 7.5);
  assert.equal(seconds("abc"), null);
  assert.equal(seconds(""), null);
});

test("quem canta a frase acompanha a edição, e frase sem cantor não ganha o campo", () => {
  const lines = rebuild([
    { start: 10, end: 12, text: "meu Cadillac", old, singers: [1, 3] },
    { start: 10, end: 12, text: "meu carango", old, singers: [2] },
    { start: 20, end: 22, text: "sem cor", singers: [] },
  ]);
  assert.deepEqual(lines.map((l) => l.singers), [[1, 3], [2], undefined]);
});
