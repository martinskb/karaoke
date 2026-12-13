// As três faixas num só AudioContext: o relógio dele é o relógio da letra.
const VOLUMES = { instrumental: 1, backing: 0, lead: 0 }; // sem a guia, nenhuma voz

export async function createPlayer(id) {
  const ctx = new AudioContext();
  const tracks = {};
  try {
    await Promise.all(Object.entries(VOLUMES).map(async ([name, volume]) => {
      const res = await fetch(`/api/songs/${id}/audio/${name}?v=2`);
      if (!res.ok) throw new Error(`faltou o áudio ${name}`);
      const gain = new GainNode(ctx, { gain: volume });
      gain.connect(ctx.destination);
      tracks[name] = { buffer: await ctx.decodeAudioData(await res.arrayBuffer()), gain };
    }));
  } catch (error) {
    ctx.close();
    throw error;
  }
  const duration = tracks.instrumental.buffer.duration;
  let sources = [];
  let startedAt = 0; // ctx.currentTime em que a música estaria no zero
  let pausedAt = 0;

  const clock = () => (sources.length ? Math.min(ctx.currentTime - startedAt, duration) : pausedAt);

  function stop() {
    for (const source of sources) source.stop();
    sources = [];
  }

  function play(lead = 0) {
    if (sources.length && clock() < duration) return;
    if (clock() >= duration) {
      stop();
      pausedAt = 0;
    }
    ctx.resume();
    const when = ctx.currentTime + 0.05 + (pausedAt ? 0 : lead);
    startedAt = when - pausedAt;
    sources = Object.values(tracks).map(({ buffer, gain }) => {
      const source = new AudioBufferSourceNode(ctx, { buffer });
      source.connect(gain);
      source.start(when, pausedAt);
      return source;
    });
  }

  function pause() {
    pausedAt = Math.max(0, clock());
    stop();
  }

  return {
    context: ctx,
    duration,
    play,
    pause,
    seek(seconds) {
      const playing = sources.length > 0;
      stop();
      pausedAt = Math.max(0, Math.min(seconds, duration));
      if (playing) play();
    },
    // segundos de silêncio que ainda faltam antes de a música começar
    get waiting() {
      return sources.length && !pausedAt ? Math.max(0, -clock()) : 0;
    },
    get ended() {
      return clock() >= duration; // position() desconta a saída e nunca chega lá
    },
    get playing() {
      return sources.length > 0 && clock() < duration;
    },
    // o que se ouve agora está atrasado em relação ao relógio
    position: () => Math.max(0, clock() - (sources.length ? ctx.outputLatency || 0 : 0)),
    setVolume(name, value) {
      tracks[name].gain.gain.value = value;
    },
    close() {
      stop();
      ctx.close();
    },
  };
}
