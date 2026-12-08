import { createLane } from "./lane.js";
import { calibrate, listMics, openMic } from "./mic.js";
import { advice } from "./notes.js";
import { paletteFrom } from "./palette.js";
import { createPlayer } from "./player.js";
import { createScore, distance } from "./score.js";
import { PRESETS, load, presetOf, save as saveAids } from "./settings.js";
import { activeAt, cue, fill, leadIn, shiftFrom } from "./sync.js";

const $ = (selector) => document.querySelector(selector);
const STATES = {
  fila: "Esperando o computador preparar", baixando: "Baixando", separando: "Separando a voz", alinhando: "Sincronizando a letra", analisando: "Lendo a melodia",
  sem_letra: "Sem letra", pronta: "Pronta", erro: "Erro",
};
const ORIGINS = {
  palavra: "Sincronia palavra por palavra",
  linha: "Sincronia por linha (o alinhamento falhou)",
  espalhada: "Sincronia estimada: use Marcar",
  ouvida: "Letra ouvida pelo app: pode ter erros, dá para colar a certa",
};

// Texto de fora (títulos, letras) só entra por textContent/append.
function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
// enquanto a ação roda o botão fica travado (sem clique duplo)
function button(label, action) {
  const node = el("button", { type: "button" }, label);
  node.onclick = async () => {
    node.disabled = true;
    try {
      await action();
    } finally {
      node.disabled = false;
    }
  };
  return node;
}
// linhas cinzas do mesmo tamanho do conteúdo que vem
const skeleton = (n) => Array.from({ length: n }, () =>
  el("li", { className: "skeleton", ariaHidden: "true" }, el("i", { className: "cover" }), el("span", {}, el("b"), el("small"))));
const minutes = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

let messageTimer;
function say(text) {
  $("#msg").textContent = text;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => ($("#msg").textContent = ""), 6000);
}
addEventListener("unhandledrejection", (event) => say(event.reason?.message ?? "Algo deu errado"));

async function api(path, method = "GET", body) {
  const res = await fetch(`/api/${path}`, {
    method,
    headers: body && { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : `Falhou (${res.status})`);
  }
  return res.json();
}

// ---------- biblioteca ----------

$("#search").onsubmit = async (event) => {
  event.preventDefault();
  const { q, language } = Object.fromEntries(new FormData(event.target));
  $("#results").replaceChildren(...skeleton(4));
  $("#preview").replaceChildren();
  let found = [];
  try {
    found = await api(`search?q=${encodeURIComponent(q)}`);
  } finally {
    $("#results").replaceChildren(...found.map((video) => resultRow(video, language)));
    if (!found.length) $("#results").replaceChildren(el("li", {}, "Nada encontrado."));
  }
};

function resultRow(video, language) {
  const preview = () => {
    const middle = Math.floor(video.duration / 2);
    $("#preview").replaceChildren(el("iframe", {
      title: "Prévia",
      allow: "autoplay",
      referrerPolicy: "strict-origin-when-cross-origin", // o player do YouTube exige
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(video.id)}?autoplay=1&start=${middle}&end=${middle + 5}`,
    }));
  };
  const add = async () => {
    await api("songs", "POST", { ...video, language });
    $("#results").replaceChildren();
    $("#preview").replaceChildren();
    await refresh();
  };
  return el("li", {}, el("img", { className: "thumb", alt: "", src: `https://i.ytimg.com/vi/${encodeURIComponent(video.id)}/mqdefault.jpg` }),
    el("span", {}, video.title, el("small", {}, `${video.channel}, ${minutes(video.duration)}`)),
    button("Prévia", preview), button("Adicionar", add));
}

let shown = "";
async function refresh() {
  const songs = await api("songs");
  const next = JSON.stringify(songs);
  if (next === shown) return; // não rouba o foco do teclado à toa
  shown = next;
  localStorage.setItem("songs", next);
  showSongs(songs);
}

function showSongs(songs) {
  $("#songs").replaceChildren(...songs.toReversed().map(songRow));
  if (!songs.length) $("#songs").replaceChildren(el("li", {}, "Nenhuma ainda. Busque a primeira acima."));
}

const cover = (art) => (art ? el("img", { src: art, alt: "" }) : el("i", { className: "cover" }));

function songRow(song) {
  const status = song.error ? `Erro: ${song.error}` : STATES[song.state];
  const actions = el("div", { className: "actions" });
  const row = el("li", {}, cover(song.art), el("span", {}, song.title, el("small", {}, status)), actions);
  const idle = ["pronta", "sem_letra", "erro"].includes(song.state);
  if (song.state === "pronta") actions.append(button("Cantar", () => sing(song)));
  actions.append(button("Pôr na fila", async () => {
    await api("queue", "POST", { song_id: song.id, name: singer(), language: song.language });
    await refreshQueue();
  }));
  if (song.state === "erro") actions.append(button("Tentar de novo", () => api(`songs/${song.id}/retry`, "POST").then(refresh)));
  if (idle) {
    actions.append(button("Trocar letra", () => openLyrics(song)), button("Renomear", async () => {
      const title = prompt("Nome da música", song.title)?.trim();
      if (!title) return;
      await api(`songs/${song.id}/title`, "PUT", { title });
      await refresh();
    }), button("Apagar", async () => {
      if (!confirm(`Apagar "${song.title}"?`)) return;
      await api(`songs/${song.id}`, "DELETE");
      await refresh();
    }));
  }
  return row;
}

// ---------- fila ----------

let queue = [];
let shownQueue = "";
const singer = () => $("#singer").value.trim() || "Anfitrião";
$("#singer").value = localStorage.getItem("singer") ?? "";
$("#singer").onchange = () => localStorage.setItem("singer", singer());

async function refreshQueue() {
  queue = await api("queue");
  showUpNext();
  const next = JSON.stringify(queue);
  if (next === shownQueue) return;
  shownQueue = next;
  $("#queue").replaceChildren(...queue.map((entry) => {
    const ready = entry.state === "pronta";
    const row = el("li", {}, el("span", {}, entry.name, el("small", {}, ready ? entry.title : `${entry.title}, ${STATES[entry.state].toLowerCase()}`)));
    if (ready) row.append(button("Começar", () => start(entry)));
    row.append(button("Tirar", () => api(`queue/${entry.item}`, "DELETE").then(refreshQueue)));
    return row;
  }));
  if (!queue.length) $("#queue").replaceChildren(el("li", { className: "empty" }, "Ninguém na fila."));
}

async function start(entry) {
  const song = (await api("songs")).find((s) => s.id === entry.song_id);
  if (player) leave();
  await sing(song, entry.item);
}

const upcoming = () => queue.find((entry) => entry.item !== turn);

function showUpNext() {
  const entry = player && upcoming();
  $("#upnext").textContent = entry ? `A seguir: ${entry.name}, ${entry.title}` : "";
  $("#startNext").hidden = !(entry && player.ended && entry.state === "pronta");
}
$("#startNext").onclick = () => start(upcoming());

// a música da vez terminou: sai da fila
async function finishTurn() {
  const done = turn;
  turn = null; // antes do await: "Começar" pode trocar a vez enquanto apagamos
  if (done) await api(`queue/${done}`, "DELETE").catch(() => {});
  await refreshQueue();
}

let room = null;

function showRoom(next) {
  room = next;
  $("#invite").hidden = !room;
  if (!room) return;
  $("#qr").parentElement.hidden = !room.open;
  if (room.open) {
    $("#qr").src = room.qr;
    const until = new Date(room.until * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    $("#qrNote").textContent = `Aponte a câmera, no mesmo Wi-Fi. Vale até ${until}.`;
  }
  $("#qrToggle").textContent = room.open ? "Desligar QR code" : "Gerar QR code";
}
$("#qrToggle").onclick = () => api("room", room.open ? "DELETE" : "POST").then(showRoom);

// abre já com o QR pronto, a não ser que você o tenha desligado
api("room").then((next) => (next && !next.open && !next.off ? api("room", "POST") : next)).then(showRoom);
// venceu com a tela aberta: some, e só volta se você pedir
setInterval(() => api("room").then(showRoom), 60000);

// ---------- letra ----------

let editing;
function openLyrics(song) {
  editing = song;
  $("#lyricsSearch").reset();
  $("#paste").reset();
  $("#candidates").replaceChildren();
  $(`#lyricsLanguage [value="${song.language}"]`).checked = true;
  $("#lyrics").showModal();
}

async function useLyrics(choice) {
  await api(`songs/${editing.id}/lyrics`, "PUT", { ...choice, language: $("#lyricsLanguage :checked").value });
  $("#lyrics").close();
  await refresh();
}

$("#lyricsSearch").onsubmit = async (event) => {
  event.preventDefault();
  const q = new FormData(event.target).get("q");
  $("#candidates").replaceChildren(el("li", {}, "Buscando…"));
  let found = [];
  try {
    found = await api(`songs/${editing.id}/lyrics?q=${encodeURIComponent(q)}`);
  } finally {
    $("#candidates").replaceChildren(...found.map(({ synced, plain, name, duration }) =>
      el("li", {}, el("span", {}, `${name} · ${minutes(duration)}${synced ? "" : " · sem tempos"}`),
        button("Usar", () => useLyrics({ synced, plain, name })))));
    if (!found.length) $("#candidates").replaceChildren(el("li", {}, "Nada encontrado. Cole a letra abaixo."));
  }
};

$("#paste").onsubmit = (event) => {
  event.preventDefault();
  return useLyrics({ synced: null, plain: new FormData(event.target).get("plain"), name: "Letra colada" });
};

// ---------- cantar ----------

let player, timing, songId, frame, drawn;
let filling = []; // [span, palavra ou linha] da linha atual

let loading = false;
let turn = null; // item da fila que está tocando
let finished = false;
let aids = load(localStorage);
let melody, score, mic, trail, loop, lineScore, ended, lane, colors;

async function sing(song, item = null) {
  if (loading || player) return; // dois cliques abririam dois tocadores
  loading = true;
  say("Carregando áudio…");
  let loaded, created;
  try {
    loaded = await api(`songs/${song.id}/timing`);
    created = await createPlayer(song.id);
  } finally {
    loading = false;
  }
  [timing, player, songId, drawn] = [loaded, created, song.id, null];
  [turn, finished] = [item, false];
  say("");
  melody = await api(`songs/${song.id}/melody`).catch(() => null);
  score = melody && createScore(melody);
  lane = melody && createLane($("#lane"), melody);
  setColors(null);
  if (song.art) paletteFrom(song.art).then((found) => songId === song.id && setColors(found));
  resetScore();
  setLoop(null);
  $("#lane").hidden = !melody;
  $("#micButton").hidden = !melody;
  $("#songTitle").textContent = song.title;
  $("#art").style.backgroundImage = song.art ? `url(${JSON.stringify(song.art)})` : "";
  $("#origin").textContent = ORIGINS[timing.source];
  $("#seek").max = player.duration;
  for (const slider of document.querySelectorAll("[data-track]")) player.setVolume(slider.dataset.track, +slider.value);
  setMarking(false);
  drawMarks();
  $("#library").hidden = true;
  $("#stage").hidden = false;
  applyAids();
  showUpNext();
  wake();
  $("#play").focus();
  tick();
}

function leave() {
  cancelAnimationFrame(frame);
  closeMic();
  player.close();
  player = null;
  turn = null;
  clearTimeout(idleTimer);
  $("#stage").hidden = true;
  $("#library").hidden = false;
}

function tick() {
  const now = player.position();
  const { line, next, count } = cue(timing, now);
  const key = `${line}:${next}`;
  if (key !== drawn) {
    if (drawn !== null) scoreLine(Number(drawn.split(":")[0]));
    drawn = key;
    draw(line, next);
  }
  $("#count").textContent = (player.waiting > 0.05 ? Math.ceil(player.waiting - 0.05) : count) ?? "";
  for (const [span, item] of filling) span.style.setProperty("--p", `${fill(item, now - timing.offset) * 100}%`);
  train(now);
  if (player.ended && !finished && loop?.b == null) {
    finished = true;
    wake();
    finishTurn();
  }
  $("#seek").value = now;
  $("#time").textContent = `${minutes(now)} / ${minutes(player.duration)}`;
  $("#play").textContent = player.playing ? "Pausar" : "Tocar";
  frame = requestAnimationFrame(tick);
}

function draw(index, nextIndex) {
  const line = timing.lines[index];
  const items = !line ? [] : line.words.length ? line.words : [line];
  filling = items.map((item) => [el("span", {}, item.text), item]);
  $("#current").replaceChildren(...(line ? filling.map(([span]) => span) : ["♪"]));
  $("#next").textContent = timing.lines[nextIndex]?.text ?? "";
  for (const node of [$("#current"), $("#next")]) {
    node.classList.remove("enter");
    void node.offsetWidth; // reinicia a animação
    node.classList.add("enter");
  }
  [...$("#marks").children].forEach((li, i) => li.classList.toggle("on", i === index));
}

function drawMarks() {
  $("#marks").replaceChildren(...timing.lines.map((line, i) =>
    el("li", {}, button(line.text, () => {
      timing.lines = shiftFrom(timing.lines, i, player.position() - timing.offset);
      save();
    }))));
}

function setMarking(on) {
  $("#mark").setAttribute("aria-pressed", on);
  $("#mark").textContent = on ? "Terminar marcação" : "Marcar";
  $("#marks").hidden = !on;
  $("#words").hidden = on;
  if (on) say("Clique na linha no instante em que ela começa.");
}

function save() {
  drawn = null;
  return api(`songs/${songId}/timing`, "PUT", timing);
}

function nudge(seconds) {
  timing.offset = Math.round((timing.offset + seconds) * 10) / 10;
  say(`Ajuste da letra: ${timing.offset} s`);
  save();
}

function toggle() {
  if ($("#calibrate").disabled) return; // a música tocaria por cima dos bipes
  if (player.playing) return player.pause();
  if (player.ended) resetScore(); // recomeçar zera
  player.play(aids.contagem ? leadIn(timing) : 0);
}

// ---------- treino ----------

function resetScore() {
  score?.reset();
  [trail, lineScore, ended] = [[], null, false];
  showScore();
}

function showScore() {
  const total = score?.total() ?? null;
  const parts = [];
  if (lineScore !== null) parts.push(`Linha: ${lineScore}`);
  if (total !== null) parts.push(`${ended ? "Nota final" : "Total"}: ${total}`);
  $("#score").textContent = parts.join(" · ");
}

function scoreLine(index) {
  const line = timing.lines[index];
  if (!line || !score) return;
  lineScore = score.total(line.start + timing.offset, line.end + timing.offset);
  showScore();
}

const DEFAULT_COLORS = { accent: "hsl(45 100% 65%)", accent2: "hsl(330 95% 72%)" };

function setColors(found) {
  colors = found ?? DEFAULT_COLORS;
  $("#stage").style.setProperty("--accent", colors.accent);
  $("#stage").style.setProperty("--accent2", colors.accent2);
  $("#stage").style.setProperty("--hue", colors.accent.match(/\d+/)[0]);
}

function train(now) {
  if (loop?.b !== undefined && (now >= loop.b || player.ended)) player.seek(Math.max(0, loop.a - 1));
  if (!melody) return showMeter([]);
  if (mic && player.playing) {
    // o atraso medido já inclui a saída, que position() também desconta
    const t = now + (player.context.outputLatency || 0) - $("#latency").value / 1000;
    const note = mic.read();
    score.add(t, note);
    trail.push({ t, note });
    trail = trail.filter((p) => p.t > t - 0.25 && p.t <= t);
  }
  if (mic && !ended && player.ended) {
    ended = true;
    showScore();
  }
  const live = mic && player.playing;
  const offsets = [];
  for (const { t, note } of live ? trail : []) {
    const ref = melody.midi[Math.floor(t / melody.hop)];
    if (note !== null && ref != null) offsets.push(distance(note, ref));
  }
  showMeter(offsets);
  const sung = live ? (trail.at(-1)?.note ?? null) : null;
  if (aids.guia) lane(now, { score, sung, mic: Boolean(mic), ...colors });
}

function showMeter(offsets) {
  $("#meter").hidden = !mic;
  const tip = advice(offsets);
  $("#meter").dataset.state = !tip ? "idle" : Math.abs(tip.off) <= 1 ? "ok" : "off";
  $("#needle").style.left = `${50 + Math.max(-2, Math.min(2, tip?.off ?? 0)) * 23}%`;
  const text = tip?.text ?? "♪";
  if ($("#tip").textContent !== text) $("#tip").textContent = text;
}

function closeMic() {
  mic?.close();
  mic = null;
  $("#micButton").textContent = "Ligar microfone";
  $("#micButton").setAttribute("aria-pressed", false);
  for (const id of ["#micChoice", "#latencyField", "#calibrate", "#meter"]) $(id).hidden = true;
}

async function startMic(deviceId) {
  closeMic();
  const current = player;
  let opened;
  try {
    opened = await openMic(current.context, deviceId, () => {
      closeMic();
      say("O microfone foi desconectado.");
    });
  } catch (error) {
    const why = { NotAllowedError: "Permissão do microfone negada no navegador.", NotFoundError: "Nenhum microfone encontrado." };
    return say(why[error.name] ?? `Microfone falhou: ${error.message}`);
  }
  if (player !== current) return opened.close(); // saiu da música enquanto abria
  mic = opened;
  localStorage.setItem("mic", mic.deviceId);
  $("#latency").value = localStorage.getItem(`latency:${mic.deviceId}`) ?? 150;
  const mics = await listMics();
  if (mic !== opened) return; // caiu ou foi desligado enquanto listava
  $("#micSelect").replaceChildren(...mics.map((m, i) =>
    el("option", { value: m.deviceId, selected: m.deviceId === opened.deviceId }, m.label || `Microfone ${i + 1}`)));
  $("#micButton").textContent = "Desligar microfone";
  $("#micButton").setAttribute("aria-pressed", true);
  for (const id of ["#micChoice", "#latencyField", "#calibrate"]) $(id).hidden = false;
  say("Use fone: a música saindo na caixa atrapalha a nota.");
}

const saveLatency = () => localStorage.setItem(`latency:${mic.deviceId}`, $("#latency").value);

$("#micButton").onclick = () => (mic ? closeMic() : startMic(localStorage.getItem("mic")));
$("#micSelect").onchange = (event) => startMic(event.target.value);
$("#latency").onchange = saveLatency;
$("#calibrate").onclick = async () => {
  player.pause();
  say("Diga \"tá\" junto com cada um dos 6 bipes.");
  $("#calibrate").disabled = true;
  const [usedMic, usedPlayer] = [mic, player];
  try {
    const seconds = await calibrate(player.context, mic);
    if (mic !== usedMic || player !== usedPlayer) return; // saiu ou desligou no meio
    if (seconds === null) return say("Não ouvi os \"tá\" suficientes. Tente de novo, mais perto do microfone.");
    $("#latency").value = Math.max(0, Math.round(seconds * 1000));
    saveLatency();
    say(`Atraso medido: ${$("#latency").value} ms`);
  } finally {
    $("#calibrate").disabled = false;
  }
};

function setLoop(next) {
  loop = next;
  $("#loop").textContent = !loop ? "Repetir trecho" : loop.b === undefined ? "Marcar fim do trecho" : "Parar repetição";
}

$("#loop").onclick = () => {
  if (loop?.b !== undefined) return setLoop(null);
  const line = timing.lines[activeAt(timing, player.position()).line];
  if (!line) return say("Espere uma linha da letra aparecer.");
  const [start, end] = [line.start + timing.offset, line.end + timing.offset];
  if (!loop) return setLoop({ a: start, end });
  setLoop({ a: Math.min(loop.a, start), b: Math.max(loop.end, end) });
};

$("#back").onclick = () => {
  leave();
  if (document.fullscreenElement) document.exitFullscreen();
};
$("#play").onclick = toggle;
$("#seek").oninput = (event) => {
  setLoop(null);
  player.seek(+event.target.value);
  if (+event.target.value < 1) resetScore();
};
$("#earlier").onclick = () => nudge(-0.5);
$("#later").onclick = () => nudge(0.5);
$("#mark").onclick = () => setMarking($("#marks").hidden);
$("#full").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $("#stage").requestFullscreen());
for (const slider of document.querySelectorAll("[data-track]")) {
  slider.oninput = () => player.setVolume(slider.dataset.track, +slider.value);
}
addEventListener("keydown", (event) => {
  // em botão, o espaço já clica
  if (!player || event.code !== "Space" || event.target.closest("button, select, input:not([type=range])") || $("#aids").open) return;
  event.preventDefault();
  toggle();
});

// ---------- ajustes ----------

function applyAids() {
  for (const node of document.querySelectorAll("[data-aid]")) node.classList.toggle("off", !aids[node.dataset.aid]);
  for (const box of document.querySelectorAll("[data-key]")) box.checked = aids[box.dataset.key];
  for (const b of document.querySelectorAll("[data-preset]")) b.setAttribute("aria-pressed", presetOf(aids) === b.dataset.preset);
  if (!aids.sincronia) setMarking(false);
  if (!aids.trecho) setLoop(null);
}

function setAids(next) {
  aids = { ...next };
  saveAids(localStorage, aids);
  applyAids();
}

$("#openAids").onclick = () => $("#aids").showModal();
for (const box of document.querySelectorAll("[data-key]")) {
  box.onchange = () => setAids({ ...aids, [box.dataset.key]: box.checked });
}
for (const b of document.querySelectorAll("[data-preset]")) b.onclick = () => setAids(PRESETS[b.dataset.preset]);

// os controles somem enquanto a música toca e voltam ao mexer
let idleTimer;
function wake() {
  $("#stage").classList.remove("idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(function hide() {
    const inUse = !player?.playing || $("#aids").open || !$("#marks").hidden || $("#stage").querySelector(".chrome :focus-visible, .chrome:hover");
    if (inUse) idleTimer = setTimeout(hide, 1000);
    else $("#stage").classList.add("idle");
  }, 3000);
}
for (const type of ["pointermove", "pointerdown", "keydown"]) addEventListener(type, () => player && wake());

// mostra na hora o que já era conhecido e atualiza por trás
const cached = JSON.parse(localStorage.getItem("songs") ?? "null");
if (cached) showSongs(cached);
else $("#songs").replaceChildren(...skeleton(3));
refresh();
refreshQueue();
setInterval(() => {
  if (!$("#library").hidden) refresh();
  refreshQueue();
}, 2000);
