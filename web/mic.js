// O áudio do microfone fica só no navegador: nada é gravado nem enviado.
import { detectPitch } from "./pitch.js";

export function latencyFrom(beeps, onsets) {
  const delays = beeps
    .map((beep) => {
      const onset = onsets.find((t) => t >= beep - 0.1 && t <= beep + 0.6);
      return onset === undefined ? null : onset - beep;
    })
    .filter((d) => d !== null)
    .sort((a, b) => a - b);
  if (delays.length < 3) return null;
  const middle = delays.length >> 1;
  return delays.length % 2 ? delays[middle] : (delays[middle - 1] + delays[middle]) / 2;
}

// Volume mínimo para valer como voz: segue o ruído da sala (o menor volume recente) em vez de um valor fixo,
// para o microfone baixo ou longe também ser ouvido. state = { floor }.
export function noiseGate(state, rms) {
  state.floor = rms < state.floor ? 0.7 * state.floor + 0.3 * rms : state.floor * 1.0003; // cai logo, sobe devagar
  return Math.min(0.02, Math.max(0.0015, state.floor * 2.5));
}
export async function listMics() {
  const devices = await navigator.mediaDevices.enumerateDevices();
  return devices.filter((d) => d.kind === "audioinput").map(({ deviceId, label }) => ({ deviceId, label }));
}

export async function openMic(context, deviceId, onLost) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      deviceId: deviceId ? { ideal: deviceId } : undefined,
      echoCancellation: false, // os três filtros distorcem a altura da voz
      noiseSuppression: false,
      autoGainControl: false,
    },
  });
  const [track] = stream.getAudioTracks();
  track.onended = onLost;
  const source = context.createMediaStreamSource(stream);
  const analyser = new AnalyserNode(context, { fftSize: 2048 });
  source.connect(analyser); // sem ligar na saída: não há retorno
  const samples = new Float32Array(analyser.fftSize);
  const fill = () => analyser.getFloatTimeDomainData(samples);
  const rms = () => Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
  const room = { floor: 0.003 };
  return {
    deviceId: track.getSettings().deviceId,
    read() {
      fill();
      return detectPitch(samples, context.sampleRate, noiseGate(room, rms()));
    },
    level() {
      fill();
      return rms();
    },
    close() {
      track.onended = null;
      track.stop();
      source.disconnect();
    },
  };
}

/** Toca 6 bipes, um por segundo; o cantor diz "tá" junto. Devolve o atraso em s. */
export async function calibrate(context, mic) {
  await context.resume();
  const beeps = Array.from({ length: 6 }, (_, i) => context.currentTime + 1 + i);
  for (const when of beeps) {
    const tone = new OscillatorNode(context, { frequency: 1000 });
    tone.connect(new GainNode(context, { gain: 0.3 })).connect(context.destination);
    tone.start(when);
    tone.stop(when + 0.08);
  }
  const onsets = [];
  let quiet = true;
  const deadline = performance.now() + 10_000;
  await new Promise((resolve) => {
    const timer = setInterval(() => {
      const level = mic.level();
      if (quiet && level > 0.05) onsets.push(context.currentTime);
      quiet = level < (quiet ? 0.05 : 0.025);
      // contexto fechado ou suspenso para o relógio: o prazo garante o fim
      if (context.state === "closed" || context.currentTime > beeps.at(-1) + 0.8 || performance.now() > deadline) {
        clearInterval(timer);
        resolve();
      }
    }, 10);
  });
  return latencyFrom(beeps, onsets);
}
