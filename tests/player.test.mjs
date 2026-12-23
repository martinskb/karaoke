import { test } from "node:test";
import assert from "node:assert/strict";
import { createPlayer } from "../web/player.js";

test("tocar de novo depois que a música acaba recomeça", async () => {
  let ctx, started = [];
  globalThis.fetch = async () => ({ ok: true, arrayBuffer: async () => null });
  globalThis.AudioContext = class {
    currentTime = 0;
    constructor() { ctx = this; }
    decodeAudioData = async () => ({ duration: 10 });
    resume() {}
    close() {}
  };
  globalThis.GainNode = class { connect() {} };
  globalThis.AudioBufferSourceNode = class {
    connect() {}
    stop() {}
    start(when, offset) { started.push(offset); }
  };

  const player = await createPlayer("x");
  player.play();
  ctx.currentTime = 20;
  assert.equal(player.playing, false);
  assert.equal(player.ended, true);
  started = [];
  player.play();
  assert.deepEqual(started, [0, 0, 0]);
  assert.equal(player.playing, true);
});

test("com espera, o som só começa depois e a contagem sabe quanto falta", async () => {
  let ctx, started = [];
  globalThis.AudioContext = class {
    currentTime = 100;
    constructor() { ctx = this; }
    decodeAudioData = async () => ({ duration: 10 });
    resume() {}
    close() {}
  };
  globalThis.AudioBufferSourceNode = class {
    connect() {}
    stop() {}
    start(when, offset) { started.push([Math.round((when - ctx.currentTime) * 100) / 100, offset]); }
  };
  const player = await createPlayer("x");
  player.play(3);
  assert.deepEqual(started[0], [3.05, 0]);
  ctx.currentTime = 101.05;
  assert.equal(Math.ceil(player.waiting), 2);
  assert.equal(player.position(), 0);
  assert.equal(player.playing, true);
  player.pause();
  assert.equal(player.waiting, 0);

  started = [];
  player.seek(4);
  player.play(3); // no meio da música não há espera
  assert.deepEqual(started[0], [0.05, 4]);
});

test("mais devagar, o arquivo é mais longo mas o tempo é o da música original", async () => {
  let ctx, asked = [], started = [];
  globalThis.fetch = async (url) => (asked.push(url), { ok: true, arrayBuffer: async () => null });
  globalThis.AudioContext = class {
    currentTime = 0;
    constructor() { ctx = this; }
    decodeAudioData = async () => ({ duration: 125 }); // 100 s a 80%
    resume() {}
    close() {}
  };
  globalThis.AudioBufferSourceNode = class {
    connect() {}
    stop() {}
    start(when, offset) { started.push(offset); }
  };
  const player = await createPlayer("x", { tone: -2, speed: 80 });
  assert.ok(asked.every((url) => url.includes("&tom=-2&vel=80")));
  assert.equal(player.duration, 100);
  player.seek(40);
  player.play();
  assert.equal(started[0], 50);
  ctx.currentTime = 10.05;
  assert.equal(Math.round(player.position()), 48);
});

test("sem a faixa compactada, usa a grande", async () => {
  const asked = [];
  globalThis.fetch = async (url) => (asked.push(url), { status: /tv|coro|voz/.test(url) ? 404 : 200, ok: !/tv|coro|voz/.test(url), arrayBuffer: async () => null });
  await createPlayer("x");
  assert.ok(["instrumental", "backing", "lead"].every((name) => asked.some((url) => url.includes(`/${name}?`))));
});
