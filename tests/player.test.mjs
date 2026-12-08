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
