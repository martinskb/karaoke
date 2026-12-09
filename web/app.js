import { createLane } from "./lane.js";
import { calibrate, listMics, openMic } from "./mic.js";
import { advice } from "./notes.js";
import { paletteFrom } from "./palette.js";
import { createPlayer } from "./player.js";
import { createScore, distance } from "./score.js";
import { PRESETS, load, presetOf, save as saveAids } from "./settings.js";
import { activeAt, cue, fill, leadIn, shiftFrom } from "./sync.js";
import { artistName, shortTitle } from "./title.js";

const $ = (selector) => document.querySelector(selector);
const DEFAULT_COLORS = { accent: "hsl(45 100% 65%)", accent2: "hsl(330 95% 72%)" };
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

const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const ytThumb = (id) => `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`;
const IDLE = ["pronta", "sem_letra", "erro"];

let songs = [];
let chosen = null; // id da música em destaque
let shownNow = "";
let shownArt = "";

const statusOf = (song) => (song.error ? `Erro: ${song.error}` : STATES[song.state]);
const picked = () => songs.find((s) => s.id === chosen);

function songRow(song, index) {
  const side = song.state === "pronta" ? artistName(song.channel) : statusOf(song);
  const row = el("button", { type: "button", className: "row-song" },
    el("span", {}, String(index + 1)), el("b", {}, shortTitle(song.title, song.channel)), el("span", {}, side));
  row.dataset.id = song.id;
  row.onclick = () => select(song.id);
  return el("li", {}, row);
}

function showSongs(next) {
  songs = next.toReversed(); // mais nova primeiro
  if (!picked()) chosen = songs[0]?.id ?? null;
  const focused = document.activeElement?.dataset.id;
  $("#songs").replaceChildren(...songs.map(songRow));
  if (!songs.length) $("#songs").replaceChildren(el("li", { className: "hint" }, "Nenhuma música ainda. Procure a primeira acima."));
  if (focused) $(`#songs [data-id="${CSS.escape(focused)}"]`)?.focus();
  filterSongs();
  showNow();
}

function select(id) {
  chosen = id;
  showNow();
}

function showNow() {
  const song = picked();
  for (const row of document.querySelectorAll("#songs [data-id]")) row.setAttribute("aria-pressed", row.dataset.id === chosen);
  const next = JSON.stringify(song ?? null);
  if (next === shownNow) return; // não rouba o foco dos botões
  const moved = !shownNow.includes(`"id":"${chosen}"`);
  shownNow = next;
  const name = song ? shortTitle(song.title, song.channel) : "O que vamos cantar?";
  $("#nowTitle").textContent = name;
  $("#nowTitle").classList.toggle("long", name.length > 22);
  $("#nowBy").textContent = song
    ? [artistName(song.channel), song.duration && minutes(song.duration), song.state !== "pronta" && statusOf(song)].filter(Boolean).join(", ")
    : "Procure uma música ao lado.";
  $("#acts").replaceChildren(...(song ? actionsFor(song) : []));
  if (moved && !calm) $("#nowTitle").animate([{ opacity: 0, translate: "0 .35em" }, { opacity: 1, translate: "0 0" }], { duration: 500, easing: "cubic-bezier(.22,1,.36,1)" });
  paint(song);
}

// a capa da música em destaque pinta a tela, como no player
async function paint(song) {
  const art = song ? song.art || ytThumb(song.id) : "";
  if (art === shownArt) return;
  shownArt = art;
  const found = (art && (await paletteFrom(art))) || DEFAULT_COLORS;
  if (art !== shownArt) return;
  const hue = found.accent.match(/\d+/)[0];
  $("#library").style.setProperty("--accent", found.accent);
  document.documentElement.style.setProperty("--hue", hue); // as janelas (letra) seguem a mesma cor
  const layer = el("div", {}, el("i", { className: "tint" }), el("i", { className: "art" }));
  layer.firstChild.style.setProperty("--hue", hue);
  if (art) layer.lastChild.style.backgroundImage = `url(${JSON.stringify(art.replace("600x600bb", "1200x1200bb"))})`;
  const clear = () => { while (layer.previousSibling) layer.previousSibling.remove(); };
  layer.onanimationend = clear;
  $("#wash").append(layer);
  if (calm) clear();
}

function actionsFor(song) {
  const quiet = (label, action) => Object.assign(button(label, action), { className: "quiet" });
  const actions = [];
  if (song.state === "pronta") actions.push(Object.assign(button("Cantar", () => sing(song)), { className: "fill" }));
  actions.push(quiet("pôr na fila", () => enqueue(song)));
  if (song.state === "erro") actions.push(quiet("tentar de novo", () => api(`songs/${song.id}/retry`, "POST").then(refresh)));
  if (IDLE.includes(song.state)) {
    actions.push(quiet("letra", () => openLyrics(song)), quiet("renomear", async () => {
      const title = prompt("Nome da música", song.title)?.trim();
      if (!title) return;
      await api(`songs/${song.id}/title`, "PUT", { title });
      await refresh();
    }), quiet("apagar", async () => {
      if (!confirm(`Apagar "${song.title}"?`)) return;
      await api(`songs/${song.id}`, "DELETE");
      await refresh();
    }));
  }
  return actions;
}

async function enqueue(song) {
  await api("queue", "POST", { song_id: song.id, name: singer(), language: song.language });
  await refreshQueue();
  fly($("#queue li:last-child b"));
}

// o nome voa até a fila: mostra para onde a música foi
function fly(target) {
  const source = $("#nowTitle");
  if (calm || !target) return;
  target.scrollIntoView({ block: "nearest", inline: "nearest" });
  const from = source.getBoundingClientRect();
  const to = target.getBoundingClientRect();
  const size = parseFloat(getComputedStyle(source).fontSize);
  const ghost = el("div", { className: "fly", ariaHidden: "true" }, source.textContent);
  Object.assign(ghost.style, { left: `${from.left}px`, top: `${from.top}px`, width: `${from.width}px`, fontSize: `${size}px` });
  $("#library").append(ghost);
  ghost.animate([{ transform: "none" }, { transform: `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(${to.height / size / 1.4})`, opacity: 0.5 }],
    { duration: 700, easing: "cubic-bezier(.6,0,.2,1)" }).onfinish = () => ghost.remove();
}

let shown = "";
async function refresh() {
  const list = await api("songs");
  const next = JSON.stringify(list);
  if (next === shown) return; // não rouba o foco do teclado à toa
  shown = next;
  localStorage.setItem("songs", next);
  showSongs(list);
}

// ---------- busca: primeiro a coleção, Enter vai ao YouTube ----------

function filterSongs() {
  const text = $("#find").value.trim().toLowerCase();
  for (const row of document.querySelectorAll("#songs [data-id]")) {
    const song = songs.find((s) => s.id === row.dataset.id);
    row.parentElement.hidden = !`${song.title} ${song.channel}`.toLowerCase().includes(text);
  }
  $("#youtube").hidden = !text || !$("#online").hidden;
}

function closeSearch() {
  $("#online").hidden = true;
  $("#songs").hidden = false;
  $("#preview").replaceChildren();
  $("#find").value = "";
  filterSongs();
}

$("#find").oninput = () => {
  $("#online").hidden = true;
  $("#songs").hidden = false;
  $("#preview").replaceChildren();
  filterSongs();
};
// chaves obrigatórias: um onkeydown que devolve false cancela a tecla, e nada era escrito
$("#find").onkeydown = (event) => {
  if (event.key === "Escape") closeSearch();
};
$("#closeSearch").onclick = closeSearch;

$("#search").onsubmit = async (event) => {
  event.preventDefault();
  const q = $("#find").value.trim();
  $("#songs").hidden = true;
  $("#youtube").hidden = true;
  $("#online").hidden = false;
  $("#results").replaceChildren(...skeleton(4));
  $("#preview").replaceChildren();
  const hint = (text) => $("#results").replaceChildren(el("li", { className: "hint" }, text));
  try {
    const found = await api(`search?q=${encodeURIComponent(q)}`);
    $("#results").replaceChildren(...found.map(resultRow));
    if (!found.length) hint("Nada encontrado.");
  } catch {
    // servidor reiniciando ou sem rede não é o mesmo que música inexistente
    hint("Não deu para procurar agora. Espere um pouco e aperte Enter de novo.");
  }
};

function resultRow(video) {
  const preview = () => {
    const middle = Math.floor(video.duration / 2);
    $("#preview").replaceChildren(el("iframe", {
      title: "Prévia",
      allow: "autoplay",
      referrerPolicy: "strict-origin-when-cross-origin", // o player do YouTube exige
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(video.id)}?autoplay=1&start=${middle}&end=${middle + 5}`,
    }));
    $("#preview").scrollIntoView({ block: "nearest" });
  };
  const add = async () => {
    await api("songs", "POST", { ...video, language: $("#online [name=language]:checked").value });
    closeSearch();
    chosen = video.id;
    shown = "";
    await refresh();
  };
  return el("li", {}, el("img", { className: "thumb", alt: "", src: ytThumb(video.id) }),
    el("span", {}, el("b", {}, video.title), el("small", {}, `${video.channel}, ${minutes(video.duration)}`)),
    el("span", { className: "choose" }, button("prévia", preview), button("adicionar", add)));
}

addEventListener("keydown", (event) => {
  if (player || event.target.closest("input, textarea, select") || document.querySelector("dialog[open]")) return;
  if (event.key === "/") {
    event.preventDefault();
    return $("#find").focus();
  }
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step || !songs.length) return;
  event.preventDefault();
  const rows = [...document.querySelectorAll("#songs li:not([hidden]) [data-id]")];
  if (!rows.length) return;
  const row = rows[(rows.findIndex((r) => r.dataset.id === chosen) + step + rows.length) % rows.length];
  select(row.dataset.id);
  row.focus();
});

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
  $("#queue").replaceChildren(...queue.map((entry, index) => {
    const ready = entry.state === "pronta";
    const row = el("li", {}, el("i", {}, String(index + 1)),
      el("span", {}, el("b", {}, shortTitle(entry.title)), el("small", {}, ready ? entry.name : `${entry.name}, ${STATES[entry.state].toLowerCase()}`)));
    if (ready) row.append(button("começar", () => start(entry)));
    const out = button("✕", () => api(`queue/${entry.item}`, "DELETE").then(refreshQueue));
    out.ariaLabel = `Tirar ${entry.title} da fila`;
    row.append(out);
    return row;
  }));
  if (!queue.length) $("#queue").replaceChildren(el("li", { className: "hint" }, "Ninguém na fila."));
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
  $("#phone").hidden = !room;
  if (!room) return;
  $("#qr").parentElement.hidden = !room.open;
  if (room.open) {
    $("#qr").src = room.qr;
    const until = new Date(room.until * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    $("#qrNote").textContent = `Aponte a câmera, no mesmo Wi-\u2060Fi. Vale até ${until}.`;
  }
  if (!room.open) $("#qrNote").textContent = "";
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
  enterStage();
}

// o nome em destaque desliza até o título do player
function enterStage() {
  const swap = () => {
    $("#nowTitle").style.viewTransitionName = "";
    $("#library").hidden = true;
    $("#stage").hidden = false;
    applyAids();
    showUpNext();
    wake();
    $("#play").focus();
    tick();
  };
  if (!document.startViewTransition || calm || $("#library").hidden) return swap();
  $("#nowTitle").style.viewTransitionName = "titulo";
  document.startViewTransition(() => {
    swap();
    $("#songTitle").style.viewTransitionName = "titulo";
  }).finished.finally(() => ($("#songTitle").style.viewTransitionName = ""));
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
else $("#songs").replaceChildren(...skeleton(5));
refresh();
refreshQueue();
setInterval(() => {
  if (!$("#library").hidden) refresh();
  refreshQueue();
}, 2000);
