# Karaokê, etapa 2: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cantar com o microfone vendo a própria nota ao lado da nota do cantor original, com pontuação e repetição de trecho.

**Architecture:** No preparo, um subprocesso extrai a melodia da voz principal (`melody.json`). No navegador, o microfone entra no mesmo `AudioContext` do tocador, a nota é detectada ali e comparada com a melodia no relógio da música.

**Tech Stack:** o da etapa 1, mais `torchcrepe`. Detecção de nota no navegador com um YIN próprio (cerca de 40 linhas, no lugar da biblioteca `pitchy`, para não precisar de build).

**Spec:** `docs/superpowers/specs/2026-12-08-karaoke-design.md`

## Global Constraints
- Microfone com `echoCancellation`, `noiseSuppression` e `autoGainControl` em `false`.
- Áudio do microfone nunca sai do navegador nem é gravado.
- A nota compara em semitons ignorando a oitava; só conta onde o original canta.
- Sem microfone, o karaokê da etapa 1 funciona igual.
- Ajustes de letra já salvos (`timing.json`) não podem ser perdidos.
- Quadro da melodia: `hop = 0.02` s.

## Review Focus
1. Permissão de microfone negada ou nenhum microfone: aviso claro, música continua (Task 5).
2. Músicas já preparadas ganham a melodia sem refazer a sincronia (Task 2).
3. Solos e trechos sem voz não derrubam a nota (Task 4).
4. Pausado não pontua; voltar um trecho substitui a tentativa anterior (Task 4).
5. Microfone desconectado no meio: aviso, sem travar (Task 5).

---

### Task 1: Melodia de referência

**Files:** Create `karaoke/melody.py`, `karaoke/gpu/pitch.py`, `tests/test_melody.py`; Modify `pyproject.toml` (`torchcrepe`).

**Produces:** `to_midi(hz: list[float], periodicity: list[float], rms: list[float]) -> list[float|None]` e `python -m karaoke.gpu.pitch <pasta>` → `melody.json` = `{"hop": 0.02, "midi": [float|null]}`.

`to_midi`: `None` se `periodicity < 0.5` ou `rms < 0.05 * percentil95(rms)`; senão `round(69 + 12*log2(hz/440), 2)`.

- [ ] Teste:
```python
def test_to_midi_gates_silence_and_noise():
    got = to_midi([440, 220, 440, 440], [0.9, 0.9, 0.2, 0.9], [0.3, 0.3, 0.3, 0.001])
    assert got == [69.0, 57.0, None, None]
```
- [ ] FAIL, implementar, PASS.
- [ ] `pitch.py`: lê `lead.flac` com `soundfile` (mono), `torchcrepe.predict(audio, sr, hop_length=round(sr*0.02), fmin=65, fmax=1000, model="full", return_periodicity=True, batch_size=512, device="cuda")`, mediana de 3 na periodicidade; grava em arquivo temporário e renomeia.
- [ ] Run nas duas músicas de `data/songs/`. Expected: `melody.json` com cerca de 50 valores por segundo; trechos de introdução em `null`. Medir tempo e pico de VRAM.
- [ ] Commit `feat: melodia de referência`.

### Task 2: Fila e API

**Files:** Modify `karaoke/jobs.py`, `karaoke/app.py`, `tests/test_jobs.py`, `tests/test_api.py`.

**Produces:** `GET /api/songs/{id}/melody` (404 se não existir).

Regras: `process` roda `pitch` se falta `melody.json`; **só alinha se falta `timing.json`**; `PUT .../lyrics` apaga `timing.json` antes de enfileirar; `start()` também enfileira música `pronta` sem `melody.json`.

- [ ] Testes:
```python
def test_backfill_keeps_adjusted_timing(...):   # pronta, timing com offset 2.5, sem melody.json
    # start() enfileira; process() chama só "pitch"; read_timing(ID)["offset"] == 2.5
def test_new_lyrics_realign(...):               # PUT lyrics -> timing.json some -> process chama "align"
def test_melody_404_then_200(...)
```
- [ ] FAIL, implementar, PASS (ajustar os testes antigos que contam as etapas). Commit `feat: melodia no preparo e na API`.

### Task 3: Detecção de nota no navegador

**Files:** Create `web/pitch.js`, `tests/pitch.test.mjs`.

**Produces:** `detectPitch(samples: Float32Array, sampleRate: number) -> number|null` (nota MIDI). YIN com limiar 0.15, faixa 65 a 1000 Hz, `null` se RMS < 0.01 ou sem mínimo abaixo do limiar; interpolação parabólica no período.

- [ ] Testes com 2048 amostras a 48000 Hz: seno de 440 Hz → 69 ±0.1; 110 Hz → 45 ±0.1; seno com 2º harmônico mais forte → ainda a fundamental; zeros → `null`; ruído aleatório com semente → `null`.
- [ ] `node --test tests/pitch.test.mjs`: FAIL, implementar, PASS. Commit `feat: detecção de nota`.

### Task 4: Pontuação

**Files:** Create `web/score.js`, `tests/score.test.mjs`.

**Produces:**
- `distance(sung: number, ref: number) -> number` em `[-6, 6)` semitons, ignorando a oitava.
- `createScore(melody) -> {add(t, midi|null), total(from = 0, to = Infinity) -> number|null, reset()}`

`add` marca o quadro `floor(t / hop)` (a última tentativa vence). Acerto: `|distance| <= 1` vale 1; `<= 2` vale 0.5; senão 0; `midi` nulo vale 0; quadro sem referência é ignorado. `total` = média dos quadros visitados no intervalo, de 0 a 100; `null` se nenhum.

- [ ] Testes:
```js
const melody = { hop: 0.02, midi: [60, 60, null, 64] };
// cantar a referência -> 100; silêncio -> 0; referência + 3 -> 0; referência - 12 -> 100
// cantar só no quadro null -> total() === null
// errar e depois acertar o mesmo quadro -> 100
assert.equal(distance(71.5, 60), -0.5);
```
- [ ] FAIL, implementar, PASS. Commit `feat: pontuação`.

### Task 5: Microfone e calibração

**Files:** Create `web/mic.js`, `tests/mic.test.mjs`; Modify `web/player.js` (expõe `context`).

**Produces:**
- `listMics() -> Promise<[{deviceId, label}]>`
- `openMic(context, deviceId, onLost) -> Promise<{read() -> number|null, level() -> number, close()}>` (`AnalyserNode` com `fftSize` 2048; `read` usa `detectPitch`; `onLost` no evento `ended` da trilha)
- `latencyFrom(beeps: number[], onsets: number[]) -> number|null`: para cada bipe, o primeiro ataque entre -0.1 e +0.6 s; devolve a mediana, ou `null` com menos de 3 pares.
- `calibrate(context, mic) -> Promise<number|null>`: 6 bipes, um por segundo; o usuário diz "tá" junto de cada um.

Microfone e atraso salvos em `localStorage` (atraso por `deviceId`, padrão 0.15 s).

- [ ] Testes de `latencyFrom`: ataques 0.2 s depois de cada bipe → 0.2; um ataque perdido ou espúrio não muda a mediana; só 2 pares → `null`.
- [ ] FAIL, implementar, PASS. Commit `feat: microfone e calibração`.

### Task 6: Tela de treino

**Files:** Modify `web/index.html`, `web/app.js`, `web/style.css`, `README.md`; Create `web/lane.js`.

**Consumes:** Tasks 2 a 5.

- [ ] "Ligar microfone", seletor de microfone, "Calibrar" e campo de atraso em ms; aviso para usar fone. Erro de permissão ou desconexão vira mensagem, sem parar a música.
- [ ] Faixa (`canvas`) de 2 s antes a 4 s depois: barras da melodia, linha fixa do "agora" e o rastro do que foi cantado, aproximado da oitava da referência; cor diferente quando acerta.
- [ ] Enquanto toca: `score.add(posição - atraso, mic.read())`. Mostra a nota da última linha e a total; ao fim da música, a nota final. Recomeçar zera.
- [ ] "Repetir trecho": primeiro clique marca o início (linha atual), segundo marca o fim, terceiro desliga.
- [ ] Verificação com a própria gravação: script em Node que passa `lead.flac` (via `ffmpeg -f f32le`) pelo `detectPitch` e pontua contra o `melody.json`. Expected: nota ≥ 85 com a voz original, 0 com silêncio, < 30 deslocada em 3 semitons.
- [ ] Verificação na tela com microfone de verdade (precisa do usuário).
- [ ] `uv run pytest && node --test tests/*.test.mjs` — tudo PASS. Commit `feat: tela de treino`.
