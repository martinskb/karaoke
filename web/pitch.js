// YIN: acha o período em que o sinal mais se repete.
const THRESHOLD = 0.25; // voz de verdade: 0.15 perdia notas (tests/selfcheck.mjs)

// gate: volume (RMS) mínimo para valer como voz; o microfone passa o que mede do ruído da sala
export function detectPitch(samples, sampleRate, gate = 0.003) {
  const energy = samples.reduce((sum, x) => sum + x * x, 0) / samples.length;
  if (energy < gate * gate) return null;
  const minLag = Math.floor(sampleRate / 1000);
  const maxLag = Math.min(Math.ceil(sampleRate / 65), samples.length >> 1);
  const width = samples.length - maxLag;
  const d = new Float32Array(maxLag + 1);
  let running = 0;
  d[0] = 1;
  for (let lag = 1; lag <= maxLag; lag++) {
    let sum = 0;
    for (let i = 0; i < width; i++) sum += (samples[i] - samples[i + lag]) ** 2;
    running += sum;
    d[lag] = running ? (sum * lag) / running : 1;
  }
  for (let lag = minLag; lag < maxLag; lag++) {
    if (d[lag] >= THRESHOLD) continue;
    while (lag + 1 < maxLag && d[lag + 1] < d[lag]) lag++;
    const [a, b, c] = [d[lag - 1], d[lag], d[lag + 1]];
    const shift = a - 2 * b + c ? (a - c) / (2 * (a - 2 * b + c)) : 0;
    return 69 + 12 * Math.log2(sampleRate / (lag + shift) / 440);
  }
  return null;
}
