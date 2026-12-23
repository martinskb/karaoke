import { test } from "node:test";
import assert from "node:assert/strict";
import { activeAt, cue, leadIn, fill, shiftFrom, nearness, spread, rowKeys, edge, hop, chorus, entered, breaks } from "../web/sync.js";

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
  assert.ok(nearness(0.2) > nearness(1.5) && nearness(1.5) > 0.5);
});

test("a borda da cor acompanha cada palavra e termina enchendo a faixa", () => {
  const keys = rowKeys([{ start: 1, end: 2, left: 50, right: 150 }, { start: 3, end: 4, left: 160, right: 300 }], 800);
  assert.equal(edge(keys, 0), 0);
  assert.equal(edge(keys, 1), 50);
  assert.equal(edge(keys, 1.5), 100);
  assert.equal(edge(keys, 4), 300);
  assert.equal(edge(keys, 9), 800);
});

test("tempos fora de ordem não fazem a cor voltar", () => {
  const keys = rowKeys([{ start: 2, end: 3, left: 0, right: 90 }, { start: 2.5, end: 2.4, left: 95, right: 200 }], 400);
  let before = 0;
  for (let t = 1; t < 5; t += 0.05) {
    const x = edge(keys, t);
    assert.ok(Number.isFinite(x) && x >= before);
    before = x;
  }
});

test("frase sem palavras marcadas divide o tempo pelo tamanho", () => {
  const parts = spread({ text: "oi casa", start: 0, end: 7 });
  assert.deepEqual(parts.map((p) => [p.text, p.start, p.end]), [["oi ", 0, 3], ["casa", 3, 7]]);
  assert.equal(spread({ text: "夜の歌", start: 0, end: 3 }).length, 3);
});

test("o refrão são as frases seguidas que voltam, sem ligar para a voz de fundo", () => {
  const lines = ["Verso um", "Vem dançar", "a noite é nossa", "Verso dois", "Vem dançar (vem)", "A noite é nossa!", "ê", "ê", "ê"].map((text) => ({ text }));
  const { inside, starts } = chorus(lines);
  assert.deepEqual([...inside].sort(), [1, 2, 4, 5]);
  assert.deepEqual([...starts], [1, 4]);
  assert.equal(chorus([]).inside.size, 0);
});

test("o refrão entra uma vez por volta, mesmo pulando a primeira frase", () => {
  const refrain = { inside: new Set([3, 4, 5]), starts: new Set([3]) };
  assert.deepEqual([entered(refrain, 2, 3), entered(refrain, 2, 4), entered(refrain, 3, 4), entered(refrain, 5, 6), entered(refrain, 2, -1)], [true, true, false, false, false]);
});

test("a casinha cai em cada palavra na hora em que ela começa", () => {
  const parts = [{ start: 1, end: 1.4, left: 0, right: 100 }, { start: 3, end: 4, left: 100, right: 300 }];
  assert.equal(hop(parts, 0), null); // longe ainda
  assert.ok(hop(parts, 0.8).y > 0); // caindo
  assert.deepEqual(hop(parts, 1), { x: 50, y: 0 });
  assert.deepEqual(hop(parts, 2), { x: 50, y: 0 }); // pausa longa: espera na palavra
  const middle = hop(parts, 2.84);
  assert.ok(middle.y > 0.9 && middle.x > 50 && middle.x < 200);
  assert.deepEqual(hop(parts, 3), { x: 200, y: 0 });
  assert.equal(hop(parts, 5), null);
});

test("palavras com tempos iguais ou trocados não quebram o pulo", () => {
  const parts = [{ start: 2, end: 3, left: 0, right: 90 }, { start: 2, end: 2, left: 95, right: 200 }, { start: 1.9, end: 3, left: 200, right: 220 }];
  for (let t = 1; t < 4; t += 0.03) {
    const at = hop(parts, t);
    assert.ok(at === null || (Number.isFinite(at.x) && at.y >= 0));
  }
});

// palavras de 100 px por letra; pausa: segundos de silêncio antes da palavra
const phrase = (text, pauses = {}) => {
  let t = 0;
  return text.split(" ").map((word, i) => {
    t += pauses[i] ?? 0;
    return { text: `${word} `, start: t, end: (t += 0.3), size: word.length * 100 };
  });
};
const rowsOf = (parts, { cuts }) => [0, ...cuts].map((from, i) => parts.slice(from, cuts[i] ?? parts.length).map((p) => p.text).join("").trim());

test("frase que cabe encolhendo um pouco fica numa linha só", () => {
  const parts = phrase("So baby yes love never");
  assert.deepEqual(breaks(parts, 2000), { cuts: [], scale: 1 });
  assert.deepEqual(breaks(parts, 1440), { cuts: [], scale: 0.8 });
});

test("frase comprida quebra na vírgula ou no respiro, não no meio da ideia", () => {
  const comma = phrase("So baby yes, love never felt so good");
  assert.deepEqual(rowsOf(comma, breaks(comma, 1700)), ["So baby yes,", "love never felt so good"]);
  const breath = phrase("I just wanna be there where you are", { 5: 0.6 });
  assert.deepEqual(rowsOf(breath, breaks(breath, 1700)), ["I just wanna be there", "where you are"]);
});

test("nenhuma linha termina em palavrinha solta, nem passa da largura", () => {
  const parts = phrase("walking down the street to the moonlight tonight");
  const cut = breaks(parts, 2000);
  assert.ok(rowsOf(parts, cut).slice(0, -1).every((row) => !/ (the|to)$/.test(row)), rowsOf(parts, cut).join(" / "));
  const long = phrase(Array(30).fill("palavra").join(" "));
  const many = breaks(long, 3000);
  const sizes = rowsOf(long, many).map((row) => row.replaceAll(" ", "").length * 100 * many.scale);
  assert.ok(sizes.every((size) => size <= 3000), String(sizes));
  assert.ok(breaks([{ text: "gigantesca", start: 0, end: 1, size: 9000 }], 1000).scale < 0.2); // uma palavra só: encolhe até caber
});
