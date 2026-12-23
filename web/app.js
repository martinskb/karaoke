import { toast } from "./toast.js";
import { editLyrics } from "./editor.js";
import { beat, burst, curtain, personColor, poster, progressBar, repaint, still, swapCover } from "./faixa.js";
import { createLane, createWave } from "./lane.js";
import { calibrate, listMics, openMic } from "./mic.js";
import { advice } from "./notes.js";
import { paletteFrom } from "./palette.js";
import { createPlayer } from "./player.js";
import { clampSpeed, clampTone, listenRemote, stageTeller, toneName } from "./remote.js";
import { createScore, distance } from "./score.js";
import { PRESETS, load, presetOf, save as saveAids } from "./settings.js";
import { activeAt, cue, leadIn, approach, chorus, entered, rollLines, shiftFrom, sweep } from "./sync.js";
import { artistName, shortTitle } from "./title.js";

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

const say = (text, options) => toast(text, options);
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

const ytThumb = (id) => `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`;
const IDLE = ["pronta", "sem_letra", "erro"];

let songs = [];
let turns = []; // a vez de cada um, pedida no celular
let order = "novas";
let chosen = null; // id da música em destaque
let shownNow = "";
let shownLook = "";

const statusOf = (song) => (song.error ? `Erro: ${song.error}` : STATES[song.state]);
const picked = () => songs.find((s) => s.id === chosen);

function songRow(song) {
  const side = song.state === "pronta" ? artistName(song.channel) : statusOf(song);
  const row = el("button", { type: "button", className: "row-song" },
    el("b", {}, shortTitle(song.title, song.channel)), el("span", {}, side));
  if (!IDLE.includes(song.state)) {
    row.classList.add("filling");
    row.prepend(progressBar(song.state));
  }
  row.dataset.id = song.id;
  row.onclick = () => select(song.id);
  return el("li", {}, row);
}

function showSongs(next) {
  songs = next.toReversed(); // mais nova primeiro
  if (!picked()) chosen = songs[0]?.id ?? null;
  const focused = document.activeElement?.dataset.id;
  const listed = order === "cantadas" ? songs.toSorted((a, b) => b.vezes - a.vezes) : order === "favoritas" ? songs.filter((s) => s.favorita) : songs;
  $("#songs").replaceChildren(...listed.map((song) => songRow(song)));
  $("#turns").replaceChildren(...turns.flatMap((entry) => {
    const song = songs.find((s) => s.id === entry.song_id);
    if (!song) return [];
    const row = el("button", { type: "button", className: "row-song", title: "Cantar agora" },
      el("b", {}, shortTitle(song.title, song.channel)), el("span", { className: "tag" }, `vez de ${entry.name}`));
    row.lastChild.style.setProperty("--voz", personColor(entry.name));
    row.onclick = () => sing(song, entry);
    return [el("li", {}, row)];
  }));
  if (songs.length && !listed.length) $("#songs").replaceChildren(el("li", { className: "hint" }, "Nenhuma favorita ainda. Escolha uma música e toque em Favoritar."));
  if (!songs.length) $("#songs").replaceChildren(el("li", { className: "hint" }, "Nenhuma música ainda. Procure a primeira acima."));
  if (focused) $(`#songs [data-id="${CSS.escape(focused)}"]`)?.focus();
  filterSongs();
  showNow();
}

for (const b of document.querySelectorAll("[data-order]")) {
  b.onclick = () => {
    order = b.dataset.order;
    for (const other of document.querySelectorAll("[data-order]")) other.setAttribute("aria-pressed", other === b);
    showSongs(songs.toReversed());
  };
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
    ? [artistName(song.channel), song.duration && minutes(song.duration), (song.state !== "pronta" || song.error) && statusOf(song)].filter(Boolean).join(", ")
    : "Procure a primeira música aqui em cima.";
  $("#acts").replaceChildren(...(song ? actionsFor(song) : []));
  if (moved && !still()) $("#nowTitle").animate([{ opacity: 0, transform: "translateX(-.5em)" }, { opacity: 1, transform: "none" }], { duration: 380, easing: "cubic-bezier(.22,1,.36,1)" });
  paint(song);
}

// a capa da música em destaque pinta a tela, como no player
async function paint(song) {
  const art = song ? song.art || ytThumb(song.id) : "";
  const look = `${art} ${song?.cores}`;
  if (look === shownLook) return;
  shownLook = look;
  swapCover($("#cover"), art || "icone.svg");
  const found = await paletteFrom(art, song?.cores);
  if (look === shownLook) repaint(found);
}

function actionsFor(song) {
  const quiet = button;
  const actions = [];
  if (song.state === "pronta") actions.push(Object.assign(button("Cantar", () => sing(song)), { className: "sing" }));
  if (song.state === "erro") actions.push(quiet("Tentar de novo", () => api(`songs/${song.id}/retry`, "POST").then(refresh)));
  if (IDLE.includes(song.state)) {
    if (song.state === "pronta") actions.push(quiet("Corrigir letra", () => editLyrics({ id: song.id, title: song.title, api })),
      quiet(song.favorita ? "★ Favorita" : "Favoritar", () => api(`songs/${song.id}/favorita`, "PUT", { favorita: !song.favorita }).then(refresh)));
    const menu = el("div", { id: "more", popover: "auto" }, quiet("Trocar letra", () => openLyrics(song)), quiet("Trocar capa", () => pickCover(song)), quiet("Renomear", async () => {
      const title = prompt("Nome da música", song.title)?.trim();
      if (!title) return;
      await api(`songs/${song.id}/title`, "PUT", { title });
      await refresh();
    }), Object.assign(quiet("Apagar música", async () => {
      if (!confirm(`Apagar "${song.title}"?`)) return;
      await api(`songs/${song.id}`, "DELETE");
      await refresh();
    }), { className: "danger" }));
    menu.addEventListener("click", () => menu.hidePopover());
    const more = el("button", { type: "button" }, "Mais");
    more.popoverTargetElement = menu;
    menu.onbeforetoggle = () => {
      const at = more.getBoundingClientRect();
      Object.assign(menu.style, { left: `${at.left}px`, top: `${at.bottom + 2}px` });
    };
    actions.push(more, menu);
  }
  return actions;
}

// a imagem escolhida vira JPEG de no máximo 1920 de lado, antes de sair do navegador
function pickCover(song) {
  const input = Object.assign(document.createElement("input"), { type: "file", accept: "image/*" });
  input.onchange = async () => {
    try {
      const image = await createImageBitmap(input.files[0]);
      const scale = Math.min(1, 1920 / Math.max(image.width, image.height));
      const canvas = new OffscreenCanvas(Math.round(image.width * scale), Math.round(image.height * scale));
      const g = canvas.getContext("2d");
      g.fillStyle = "#000"; // PNG com fundo transparente
      g.fillRect(0, 0, canvas.width, canvas.height);
      g.drawImage(image, 0, 0, canvas.width, canvas.height);
      const body = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.9 });
      const res = await fetch(`/api/songs/${song.id}/art`, { method: "PUT", body });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Falhou (${res.status})`);
      say(image.width < 1280 ? "Capa trocada. A imagem é pequena e pode ficar borrada." : "Capa trocada.");
      await refresh();
    } catch (error) {
      say(error.name === "InvalidStateError" ? "Não consegui abrir essa imagem." : error.message);
    }
  };
  input.click();
}

let shown = "";
async function refresh() {
  const [list, waiting] = await Promise.all([api("songs"), api("vez")]);
  const next = JSON.stringify([list, waiting]);
  if (next === shown) return; // não rouba o foco do teclado à toa
  shown = next;
  turns = waiting;
  localStorage.setItem("songs", JSON.stringify(list));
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

function showOnline(on) {
  $("#online").hidden = !on;
  for (const id of ["#songs", "#turns", "#orders"]) $(id).hidden = on;
}

function closeSearch() {
  showOnline(false);
  $("#preview").replaceChildren();
  $("#find").value = "";
  filterSongs();
}

$("#find").oninput = () => {
  showOnline(false);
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
  $("#youtube").hidden = true;
  showOnline(true);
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
    el("span", {}, el("b", {}, video.title), el("small", {}, `${video.channel}, ${minutes(video.duration)}`, video.timed ? el("em", { className: "timed" }, " letra com tempo") : "")),
    el("span", { className: "choose" }, button("Prévia", preview), button("Baixar", add)));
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
let rows = []; // as faixas da frase cantada

let loading = false;
let finished = false;
let aids = load(localStorage);
let melody, score, mic, trail, loop, ended, lane, wave, refrain, last;

let playing; // a música no palco
let singer = ""; // de quem é a vez
let tone = 0; // semitons
let speed = 100; // % da velocidade original

async function sing(song, entry) {
  if (loading || player) return; // dois cliques abririam dois tocadores
  loading = true;
  [playing, singer, tone, speed] = [song, entry?.name ?? "", 0, 100];
  say("Carregando áudio…");
  let loaded, created;
  try {
    loaded = await api(`songs/${song.id}/timing`);
    created = await createPlayer(song.id);
  } finally {
    loading = false;
  }
  [timing, player, songId, drawn] = [loaded, created, song.id, null];
  if (entry) {
    turns = turns.filter((t) => t !== entry);
    api(`vez/${entry.item}`, "DELETE").catch(() => {}); // já saiu da lista: canta do mesmo jeito
  }
  showTuning();
  tell();
  finished = false;
  say("");
  melody = await api(`songs/${song.id}/melody`).catch(() => null);
  score = melody && createScore(melody);
  lane = melody && createLane($("#lane"), melody);
  $("#wave").replaceChildren();
  wave = melody && !still() ? createWave($("#wave"), melody) : null;
  refrain = chorus(timing.lines);
  last = -1;
  select(song.id); // a cor da tela passa a ser a desta música
  const art = song.art || ytThumb(song.id);
  paletteFrom(art, song.cores).then(() => songId === song.id && poster($("#poster"), art)); // depois da cor trocada
  api(`songs/${song.id}/notas`).catch(() => []).then(([best]) => songId === song.id && ($("#record").textContent = best ? `Recorde: ${best.nota}, de ${best.nome}` : ""));
  resetScore();
  setLoop(null);
  $("#lane").hidden = !melody;
  $("#micButton").hidden = !melody;
  $("#songTitle").textContent = shortTitle(song.title, song.channel);
  $("#singer").textContent = singer ? `${singer} cantando` : artistName(song.channel);
  $("#sleeve").style.backgroundImage = `url(${JSON.stringify(song.art || ytThumb(song.id))})`;
  $("#roll").lines = null;
  showAfter();
  $("#origin").textContent = ORIGINS[timing.source];
  $("#seek").max = player.duration;
  applyVolumes();
  setMarking(false);
  drawMarks();
  enterStage();
}

// de quem é a próxima vez, no alto do palco
function showAfter() {
  const next = nextEntry();
  $("#after").replaceChildren(...(next ? ["A seguir ", el("b", {}, next.name), `, ${shortTitle(next.title, next.channel)}`] : []));
}

// a voz em três modos, os mesmos da TV: volume de [apoio, original]
const VOICES = { instrumental: [0, 0], apoio: [1, 0], original: [1, 1] };
const track = (name) => $(`[data-track=${name}]`);
const voiceNow = () => Object.keys(VOICES).find((k) => VOICES[k][0] === +track("backing").value && VOICES[k][1] === +track("lead").value);

function applyVolumes() {
  document.querySelectorAll("[data-track]").forEach((s) => player.setVolume(s.dataset.track, +s.value));
  for (const b of document.querySelectorAll("[data-voz]")) b.setAttribute("aria-pressed", b.dataset.voz === voiceNow());
}

function setVoice(kind) {
  [track("backing").value, track("lead").value] = VOICES[kind];
  applyVolumes();
  tell();
}
for (const b of document.querySelectorAll("[data-voz]")) b.onclick = () => setVoice(b.dataset.voz);

function enterStage() {
  curtain(() => {
    if (!player) return;
    $("#library").hidden = true;
    $("#stage").hidden = false;
    applyAids();
    wake();
    $("#play").focus();
    cancelAnimationFrame(frame);
    tick();
  }, singer);
}

function leave() {
  cancelAnimationFrame(frame);
  closeMic();
  clearTimeout(tuneTimer);
  player.close();
  player = null;
  tell();
  clearTimeout(idleTimer);
  refresh();
  return curtain(() => {
    if (player) return; // já entrou outra
    $("#stage").hidden = true;
    $("#library").hidden = false;
  });
}

function tick() {
  const now = player.position();
  const { line, next, count } = cue(timing, now);
  const key = `${line}:${next}`;
  if (key !== drawn) {
    showScore();
    drawn = key;
    draw(line, next);
    if (entered(refrain, last, line)) burst($("#burst"));
    if (line >= 0) last = line;
  }
  beat($("#count"), String((player.waiting > 0.05 ? Math.ceil(player.waiting - 0.05) : count) ?? ""));
  wave?.(now, refrain.inside.has(line));
  sweep(rows, now - timing.offset);
  if (timing.lines[next]) approach($("#roll"), next, timing.lines[next].start - (now - timing.offset));
  train(now);
  if (player.ended && !finished && loop?.b == null) {
    finished = true;
    wake();
    tell();
    showResult();
  }
  $("#seek").value = now;
  $("#time").textContent = `${minutes(now)} / ${minutes(player.duration)}`;
  $("#play").textContent = player.playing ? "Pausar" : "Tocar";
  frame = requestAnimationFrame(tick);
}

function draw(index, nextIndex) {
  rows = rollLines($("#roll"), timing.lines, index, nextIndex);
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
  if (player.playing) player.pause();
  else {
    if (player.ended) { // recomeçar zera
      resetScore();
      finished = false;
    }
    player.play(aids.contagem ? leadIn(timing) : 0);
  }
  tell();
}

// ---------- tom, velocidade e controle pelo celular ----------

const tell = stageTeller("", () => player && !finished && { song_id: songId, nome: singer, pausado: !player.playing, tom: tone, velocidade: speed, voz: Math.max(0, Object.keys(VOICES).indexOf(voiceNow())), pos: player.position() });
setInterval(() => player && tell(), 5000); // se o servidor reiniciou, ele volta a saber o que toca

function showTuning() {
  $("#tone").textContent = toneName(tone).replace("Tom ", "");
  $("#speed").textContent = `${speed}%`;
}

let tuneTimer;
function tune(next) {
  tone = clampTone(next.tone ?? tone);
  speed = clampSpeed(next.speed ?? speed);
  showTuning();
  tell();
  clearTimeout(tuneTimer);
  tuneTimer = setTimeout(applyTuning, 700); // vários toques seguidos viram uma troca só
}

// a música segue como está enquanto o servidor prepara as faixas novas
async function applyTuning() {
  const [old, want] = [player, `${tone}:${speed}`];
  say("Preparando o tom e a velocidade…", { ms: 20000 });
  let next;
  try {
    next = await createPlayer(songId, { tone, speed, shared: old.context });
  } catch (error) {
    return player === old && say(error.message, { error: true });
  }
  if (player !== old || want !== `${tone}:${speed}`) return next.release(); // saiu da música ou já pediu outro
  const [at, going] = [old.position(), old.playing];
  old.release();
  player = next;
  applyVolumes();
  player.seek(at);
  if (going) player.play();
  $("#seek").max = player.duration;
  say(`${toneName(tone)}, velocidade ${speed}%`);
}

for (const b of document.querySelectorAll("[data-step]")) {
  b.onclick = () => tune({ [b.dataset.step]: (b.dataset.step === "tone" ? tone : speed) + Number(b.dataset.by) });
}

listenRemote("", ({ acao, valor }) => {
  if (!player) return;
  if (acao === "pausa" && !finished) toggle();
  if (acao === "encerrar") {
    player.pause();
    finished = true;
    showResult();
    tell();
  }
  if (acao === "voz") {
    const kinds = Object.keys(VOICES);
    setVoice(kinds[valor] ?? kinds[(kinds.indexOf(voiceNow()) + 1) % kinds.length]);
    say($(`[data-voz=${voiceNow()}]`).textContent, { icon: "voice" });
  }
  if (acao === "tom") tune({ tone: valor ?? 0 });
  if (acao === "velocidade") tune({ speed: valor ?? 100 });
});

// ---------- fim da música: nota, recordes e quem é o próximo ----------

onresize = () => (drawn = null); // as faixas são medidas de novo

const nextEntry = () => turns.find((t) => songs.some((s) => s.id === t.song_id));

const showRanking = (list) => $("#ranking").replaceChildren(...list.map(({ nome, nota }) => el("li", {}, el("span", {}, nome), el("b", {}, String(nota)))));

// a faixa enche até a nota e o número sobe junto
let note = 0;
function countUp(total) {
  const [bar, number] = [$("#resultBand i"), $("#resultNote")];
  bar.style.transform = `scaleX(${total / 100})`;
  number.textContent = total;
  if (still()) return;
  const time = 1400;
  const filling = bar.animate([{ transform: "scaleX(0)" }, { transform: `scaleX(${total / 100})` }], { duration: time, easing: "linear" });
  const step = () => {
    number.textContent = Math.round(total * Math.min(1, (filling.currentTime ?? time) / time));
    if (filling.playState === "running") requestAnimationFrame(step);
  };
  step();
}

async function showResult() {
  const [current, total] = [songId, score?.total() ?? null];
  turns = await api("vez").catch(() => turns);
  const next = nextEntry();
  if (songId !== current || !player || !finished || (total === null && !next)) return;
  $("#resultTitle").textContent = shortTitle(playing.title, playing.channel);
  $("#resultScore").hidden = total === null;
  if (total !== null) {
    const best = await api(`songs/${current}/notas`).catch(() => []);
    if (!player || !finished) return;
    note = total;
    $("#result").classList.toggle("record", best.length > 0 && total > best[0].nota);
    $("#resultTip").textContent = !best.length ? "Primeira nota desta música." : total > best[0].nota ? `Novo recorde! O anterior era ${best[0].nota}, de ${best[0].nome}.` : `O recorde é ${best[0].nota}, de ${best[0].nome}.`;
    $("#saveScore").hidden = false;
    $("#saveScore").nome.value = singer || (localStorage.getItem("singer") ?? "");
    showRanking(best);
  }
  $("#resultNext").textContent = next ? `A seguir: ${next.name}, com ${shortTitle(next.title, next.channel)}` : "";
  $("#nextTurn").hidden = !next;
  if (!$("#result").open) $("#result").showModal();
  if (total !== null) countUp(total);
}

$("#saveScore").onsubmit = async (event) => {
  event.preventDefault();
  const nome = event.target.nome.value.trim();
  if (!nome) return;
  localStorage.setItem("singer", nome);
  showRanking(await api(`songs/${songId}/notas`, "POST", { nome, nota: note }));
  event.target.hidden = true;
};
$("#again").onclick = () => {
  $("#result").close();
  player.seek(0);
  resetScore();
  finished = false;
  if (!player.playing) toggle();
};
$("#leaveResult").onclick = () => {
  $("#result").close();
  leave();
};
$("#nextTurn").onclick = async () => {
  const entry = nextEntry();
  $("#result").close();
  leave();
  if (entry) await sing(songs.find((s) => s.id === entry.song_id), entry);
};

// ---------- treino ----------

function resetScore() {
  score?.reset();
  [trail, ended] = [[], false];
  showScore();
}

function showScore() {
  const total = score?.total() ?? null;
  $("#score").textContent = total ?? "";
}

function train(now) {
  if (loop?.b !== undefined && (now >= loop.b || player.ended)) player.seek(Math.max(0, loop.a - 1));
  if (!melody) return showMeter([]);
  if (mic && player.playing) {
    // o atraso medido já inclui a saída, que position() também desconta
    const t = now + ((player.context.outputLatency || 0) - $("#latency").value / 1000) * (speed / 100);
    const heard = mic.read();
    const note = heard === null ? null : heard - tone; // compara no tom original, o da melodia guardada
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
  if (aids.guia) lane(now, { score, sung, mic: Boolean(mic), accent: "#ffd66b" });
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
  tell();
  if (+event.target.value < 1) resetScore();
};
$("#earlier").onclick = () => nudge(-0.5);
$("#later").onclick = () => nudge(0.5);
$("#mark").onclick = () => setMarking($("#marks").hidden);
$("#full").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $("#stage").requestFullscreen());
for (const slider of document.querySelectorAll("[data-track]")) {
  slider.oninput = applyVolumes;
}
addEventListener("keydown", (event) => {
  // em botão, o espaço já clica
  if (!player || event.code !== "Space" || event.target.closest("button, select, input:not([type=range])") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  toggle();
});

// ---------- ajustes ----------

function applyAids() {
  for (const node of document.querySelectorAll("[data-aid]")) node.classList.toggle("off", !aids[node.dataset.aid]);
  for (const box of document.querySelectorAll("[data-key]")) box.checked = aids[box.dataset.key];
  $("#roll").classList.toggle("solo", !aids.proxima);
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
setInterval(() => {
  if (!$("#library").hidden) refresh();
}, 2000);
