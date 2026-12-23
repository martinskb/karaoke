// Tela da TV: letra grande e quatro setas.
import { paletteFrom } from "./palette.js";
import { createLane } from "./lane.js";
import { street } from "./rua.js";
import { cue, leadIn, approach, chorus, entered, rollLines, sweep } from "./sync.js";
import { beat, burst, curtain, personColor, poster, progressBar, repaint, still, swapCover } from "./faixa.js";
import { artistName, shortTitle } from "./title.js";
import { toast } from "./toast.js";
import * as nativo from "./nativo.js";
import { clampSpeed, clampTone, listenRemote, stageTeller, toneName } from "./remote.js";

const $ = (selector) => document.querySelector(selector);
const screen = new URLSearchParams(location.search).get("tela") ?? "";
// o modo atual e o próximo tocam juntos, um mudo: trocar de modo vira só uma troca de volume
const players = document.querySelectorAll("audio");
let [audio, shadow] = players; // audio é o que se ouve e marca o tempo
const STATES = { fila: "na fila de preparo", baixando: "baixando", separando: "separando vozes", analisando: "ouvindo a melodia", alinhando: "marcando a letra", sem_letra: "sem letra", erro: "deu erro" };

let songs = [];
let queue = [];
let turns = []; // a vez de cada um, pedida no celular
let computer = true;
let now = null; // { song, name, timing, drawn, rows }
let waiting = null; // contagem antes do play
const MODES = { tv: "Instrumental", apoio: "Apoio", guia: "Original" };
let mode = localStorage.getItem("mode");
if (!MODES[mode]) mode = "tv";
let switching = false;
let shown = "";

function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

let drawing = false; // o Android está desenhando o palco por cima da página (ver nativo.js)
function say(text, options = {}) {
  if (!drawing) return toast(text, options);
  const { error = false, dots = 0, ms = error ? 6000 : 2600 } = options;
  nativo.stage().say(text ?? "", dots, error, ms);
}

// modo leve: se o aparelho não acompanha, a TV larga os enfeites sozinha. ?leve=1 força, ?leve=0 desfaz
const wanted = new URLSearchParams(location.search).get("leve");
if (wanted !== null) localStorage.setItem("leve", wanted === "1" ? "1" : "0");
const road = street($("#road")); // as janelas acendem conforme a música anda
let lite = localStorage.getItem("leve") === "1"; // o automático vale só até fechar o app
document.body.classList.toggle("lite", lite);
const frames = []; // intervalos entre quadros enquanto a música toca
function watchFrames(now) {
  if (lite || audio.paused || now === undefined) return;
  const last = frames.last;
  frames.last = now;
  if (last === undefined) return;
  if (frames.push(now - last) < 240) return;
  const median = frames.sort((a, b) => a - b)[120];
  frames.length = 0;
  if (median > 28) { // o stick costuma fechar em 19 ms; passou disso, não dá conta
    lite = true;
    document.body.classList.add("lite");
    say("Modo leve ligado: sem enfeites para a música rodar solta", { icon: "info" });
  }
}

async function api(path, method = "GET", body) {
  const joint = path.includes("?") ? "&" : "?";
  const response = await fetch(`/api/${path}${joint}tela=${encodeURIComponent(screen)}`,
    { method, headers: body && { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (response.status === 403) throw new Error("A TV perdeu o acesso. Feche e abra o app de novo.");
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? "O karaokê não respondeu.");
  return response.json();
}

let painted;
async function paint(song) {
  const look = `${song?.art} ${song?.cores}`;
  if (look === painted) return;
  painted = look;
  const found = await paletteFrom(song?.art, song?.cores);
  if (look === painted) repaint(found);
}

// a música escolhida, na faixa âmbar. step: de que lado ela veio
let painting;
function feature(song, detail = "", step = 0) {
  if (now) return;
  const text = song ? shortTitle(song.title, song.channel) : "Peça uma música pelo celular";
  $("#artist").textContent = detail;
  clearTimeout(painting);
  painting = setTimeout(() => {
    if (now) return;
    paint(song);
    swapCover($("#cover"), song?.art || "icone.svg", step || 1);
  }, painted === undefined ? 0 : 200); // passando rápido, a capa e a cor esperam
  if ($("#title").textContent === text) return;
  const inner = el("span", {}, text);
  $("#title").replaceChildren(inner);
  $("#title").classList.toggle("long", text.length > 18);
  if (step && !still()) inner.animate([{ transform: `translate3d(0, ${step * 45}%, 0)`, opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 260, easing: "cubic-bezier(.22, 1, .36, 1)" });
  scrollTitle(inner);
}

// título cortado: depois de uma pausa ele rola sozinho até o fim. Um elemento só, só transform
let marqueeTimer;
function scrollTitle(inner) {
  clearTimeout(marqueeTimer);
  if (still()) return;
  marqueeTimer = setTimeout(() => {
    const hidden = inner.offsetWidth - $("#title").clientWidth;
    if (hidden <= 0) return;
    $("#title").style.textOverflow = "clip";
    inner.animate([{ transform: "none" }, { transform: `translateX(-${hidden + 8}px)` }],
      { duration: Math.max(1500, hidden * 14), easing: "linear", fill: "forwards" });
  }, 1000);
  $("#title").style.textOverflow = "";
}

// a lista desliza para a escolhida cair na faixa: só mudam de lugar a lista e a linha que cruzou
let place = 0;
function slide(button) {
  const items = [...$("#list").children];
  const at = items.indexOf(button.parentElement);
  items.forEach((li, i) => (li.className = i === at ? "at" : i > at ? `below${i === at + 1 ? " first" : ""}` : ""));
  $("#list").style.transform = `translate3d(0, calc(var(--alto) - ${at} * var(--linha)), 0)`;
  $("#place").textContent = items.length > 1 ? `${at + 1} de ${items.length}` : "";
  const step = Math.sign(at - place);
  place = at;
  return step;
}

function row(key, song, label, detail, action) {
  const button = el("button", { type: "button" }, el("b", {}, el("span", {}, label)), el("small", {}, detail));
  button.dataset.key = key;
  button.dataset.song = song.id;
  button.onfocus = () => feature(song, detail, slide(button));
  button.onclick = action;
  return el("li", {}, button);
}

const ORDERS = { novas: "Mais novas", cantadas: "Mais cantadas", favoritas: "Favoritas" };
let order = "novas";

function ordered(kind) {
  const ready = songs.filter((s) => s.state === "pronta").reverse(); // mais nova primeiro
  if (kind === "cantadas") return ready.sort((a, b) => b.vezes - a.vezes);
  return kind === "favoritas" ? ready.filter((s) => s.favorita) : ready;
}

function turnOrder(step) {
  const kinds = Object.keys(ORDERS).filter((kind) => kind === "novas" || ordered(kind).length);
  order = kinds[(kinds.indexOf(order) + step + kinds.length) % kinds.length];
  document.activeElement?.blur();
  place = 0;
  showHome();
}

async function toggleFavorite() {
  const song = songs.find((s) => s.id === document.activeElement?.dataset.song);
  if (!song) return;
  song.favorita = !song.favorita;
  say(song.favorita ? "Marcada como favorita" : "Saiu das favoritas");
  await api(`songs/${song.id}/favorita`, "PUT", { favorita: song.favorita }).catch((error) => say(error.message, { error: true }));
  if (!ordered(order).length) order = "novas";
  showHome();
}

function showHome() {
  const next = JSON.stringify([songs, queue, turns, order]);
  if (next === shown) return;
  shown = next;
  const held = document.activeElement?.dataset?.key;
  const rows = [];
  for (const entry of turns) {
    const song = songs.find((s) => s.id === entry.song_id);
    if (song) rows.push(row(entry.item, song, shortTitle(song.title, song.channel), `vez de ${entry.name}`, () => take(entry)));
    if (song) {
      const tag = rows.at(-1).querySelector("small");
      tag.className = "tag";
      tag.style.setProperty("--voz", personColor(entry.name));
      rows.at(-1).firstChild.classList.add("turn");
    }
  }
  for (const song of ordered(order)) {
    rows.push(row(song.id, song, shortTitle(song.title, song.channel), `${song.favorita ? "★ " : ""}${artistName(song.channel)}`, () => play(song)));
  }
  $("#list").replaceChildren(...rows);
  $("#list").classList.add("fresh"); // lista refeita já nasce no lugar, sem deslizar
  const buttons = [...document.querySelectorAll("#list button")];
  const chosen = buttons.find((b) => b.dataset.key === held) ?? buttons[0];
  chosen?.focus({ preventScroll: true });
  chosen?.onfocus(); // sem o foco da janela o evento não dispara
  void $("#list").offsetHeight;
  $("#list").classList.remove("fresh");
  $("#place").hidden = !chosen;
  if (!rows.length) feature(null);
  $("#orders").replaceChildren(...Object.entries(ORDERS).map(([kind, label]) => el(kind === order ? "b" : "span", {}, label)));
  $("#queue").replaceChildren(...queue.slice(0, 2).map((entry, i) => {
    const more = i === 1 && queue.length > 2 ? ` e mais ${queue.length - 2}` : "";
    const state = computer ? STATES[entry.state] ?? entry.state : "espera o computador";
    return el("li", { className: "filling" }, progressBar(entry.state), el("span", {}, shortTitle(entry.title)), el("small", {}, state + more));
  }));
}

async function refresh() {
  let room, status;
  [songs, queue, turns, status, room] = await Promise.all([api("songs"), api("queue"), api("vez"), api("status"), api("room")]);
  computer = status.computer;
  $("#off").hidden = computer;
  if (room && !room.open && !room.off) room = await api("room", "POST");
  $("#invite").hidden = !room?.open;
  if (room?.open && $("#qr").src !== room.qr) $("#qr").src = room.qr;
  showHome();
  if (now) showAfter();
  if (now) tell(); // se o servidor reiniciou, ele volta a saber o que toca
}

function stopWaiting() {
  clearInterval(waiting);
  waiting = null;
  $("#count").textContent = "";
}

function countdown(seconds, then) {
  stopWaiting();
  let left = seconds;
  beat($("#count"), String(left));
  waiting = setInterval(() => {
    left -= 1;
    beat($("#count"), left > 0 ? String(left) : "");
    if (left <= 0) {
      stopWaiting();
      then();
    }
  }, 1000);
}

function start() {
  audio.play().catch(() => halt(true)); // navegador pode exigir um OK antes do som
  shadow.play().catch(() => {});
}

// o palco do Android recebe o relógio e o que está escrito no alto; ele calcula o resto
const clock = () => drawing && nativo.stage().clock(audio.currentTime, !audio.paused, speed / 100, audio.duration || 0);
const report = () => drawing && nativo.stage().state(JSON.stringify({
  paused: !$("#paused").hidden, voice: $("#voice").textContent, after: $("#after b")?.textContent ?? "", notes: notesOn, count: $("#count").textContent }));
if (nativo.stage()) {
  const watcher = new MutationObserver(report);
  for (const node of [$("#stage header"), $("#count")]) watcher.observe(node, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
  for (const player of document.querySelectorAll("audio")) {
    for (const event of ["playing", "pause", "seeked", "ratechange"]) player.addEventListener(event, clock);
  }
}

function openNative(turn) {
  document.body.classList.add("nativo"); // a página fica montada, mas não se pinta
  const { song, name, timing } = turn;
  rollLines($("#roll"), timing.lines, -1, 0);
  nativo.open({ box: $("#roll"), timing, bursts: [...turn.chorus.starts], title: $("#songTitle").textContent, singer: $("#singer").textContent,
    cover: name && personColor(name), call: name });
  drawing = true;
  turn.poster.then(() => now === turn && nativo.pictures({ poster: $("#poster"), art: song.art, road: $("#road") })).catch(() => {}); // sem figuras, fica a letra
  turn.melody.then((melody) => now === turn && melody && nativo.melody(melody));
  clock();
  report();
}

function closeNative() {
  if (!drawing) return;
  drawing = false;
  nativo.stage().close(nativo.colorOf("var(--ambar)"));
}

// o app avisa quando não conseguiu abrir a música: a página volta a desenhar
window.semPalco = () => {
  drawing = false;
  document.body.classList.remove("nativo");
  if (now) now.drawn = null;
};

function halt(on) {
  $("#paused").hidden = !on;
  document.body.classList.toggle("halt", on);
}

const pause = () => players.forEach((player) => player.pause());

const after = (kind) => {
  const kinds = Object.keys(MODES);
  return kinds[(kinds.indexOf(kind) + 1) % kinds.length];
};

let tone = 0; // semitons
let speed = 100; // % da velocidade original
const track = (kind, at = tone) => `/api/songs/${now.song.id}/audio/${kind}?v=2${at ? `&tom=${at}` : ""}&tela=${encodeURIComponent(screen)}`;

function source(player, kind) {
  player.src = track(kind);
  player.volume = player === audio ? 1 : 0;
  player.defaultPlaybackRate = player.playbackRate = speed / 100; // trocar o src volta ao "default"
}

let fading;
function load() {
  clearInterval(fading);
  switching = false;
  source(audio, mode);
  source(shadow, after(mode));
}

// o mudo persegue o que toca, mudando um pouco a velocidade, sem ninguém ouvir
function follow() {
  // mudo ainda carregando: mexer no tempo a cada quadro faria ele nunca terminar
  if (audio.paused || shadow.paused || audio.volume < 1 || shadow.seeking || shadow.readyState < 3) return;
  const behind = audio.currentTime - shadow.currentTime;
  if (Math.abs(behind) > 0.3) shadow.currentTime = audio.currentTime;
  const nudge = Math.abs(behind) < 0.02 ? 0 : Math.max(-0.05, Math.min(0.05, Math.round(behind * 100) / 100));
  const rate = speed / 100 + nudge;
  if (shadow.playbackRate !== rate) shadow.playbackRate = rate;
}

// ---------- tom, velocidade e controle pelo celular ----------

const tell = stageTeller(screen, () => now && !upcoming && { song_id: now.song.id, nome: now.name, pausado: audio.paused && !waiting, tom: wantedTone, velocidade: speed, voz: voiceDots() - 1, pos: audio.currentTime });

let wantedTone = 0;
let toneTimer;
function askTone(value) {
  wantedTone = clampTone(value);
  say(toneName(wantedTone), { ms: 5000 });
  tell();
  clearTimeout(toneTimer);
  toneTimer = setTimeout(applyTone, 700); // vários toques seguidos viram uma troca só
}

// a música segue no tom antigo enquanto o servidor prepara o novo
async function applyTone() {
  const [turn, value] = [now, wantedTone];
  if (!turn || value === tone) return;
  try {
    const ready = await fetch(track(mode, value), { headers: { Range: "bytes=0-1" } });
    if (!ready.ok) throw new Error("Não consegui mudar o tom agora.");
  } catch (error) {
    if (now !== turn) return;
    wantedTone = tone;
    tell();
    return say(error.message, { error: true });
  }
  if (now !== turn || value !== wantedTone) return;
  const [at, playing] = [audio.currentTime, !audio.paused];
  tone = value;
  load();
  for (const player of players) player.currentTime = at;
  if (playing) start();
}

function setSpeed(value) {
  speed = clampSpeed(value);
  for (const player of players) player.defaultPlaybackRate = player.playbackRate = speed / 100;
  say(speed === 100 ? "Velocidade original" : `Velocidade ${speed}%`);
  tell();
}

listenRemote(screen, ({ acao, valor }) => {
  if (!now?.timing) return;
  if (acao === "encerrar") return upcoming ? startNext() : finish();
  if (upcoming) return;
  if (acao === "pausa") toggle();
  if (acao === "voz") askMode(Object.keys(MODES)[valor] ?? after(mode));
  if (acao === "tom") askTone(valor ?? 0);
  if (acao === "velocidade") setSpeed(valor ?? 100);
});

// ---------- a seguir ----------

let upcoming = null; // { entry, timer } entre uma música e outra

function finish() {
  const entry = turns.find((t) => songs.some((s) => s.id === t.song_id));
  if (!entry) return leaveStage();
  stopWaiting();
  pause();
  let left = 10;
  $("#nextWho").textContent = entry.name;
  $("#next").style.setProperty("--voz", personColor(entry.name));
  $("#nextTitle").textContent = shortTitle(entry.title, entry.channel);
  const show = () => ($("#nextIn").textContent = `Começa em ${left}. OK começa já, Voltar sai.`);
  show();
  if (drawing) {
    closeNative();
    curtain(() => ($("#next").hidden = false));
  } else $("#next").hidden = false;
  upcoming = { entry, timer: setInterval(() => {
    left -= 1;
    if (left > 0) show();
    else startNext();
  }, 1000) };
  tell();
}

function closeNext() {
  clearInterval(upcoming?.timer);
  upcoming = null; // a tela do próximo só some quando a música dele entra
}

function startNext() {
  const { entry } = upcoming;
  closeNext();
  take(entry);
}

function take(entry) {
  turns = turns.filter((t) => t !== entry);
  api(`vez/${entry.item}`, "DELETE").catch(() => {}); // já saiu da lista: toca do mesmo jeito
  play(songs.find((s) => s.id === entry.song_id), entry.name);
}

async function play(song, name = "") {
  const turn = { song, name, drawn: null, rows: [] };
  now = turn;
  clearTimeout(toneTimer);
  [tone, wantedTone, speed] = [0, 0, 100];
  try {
    turn.timing = await api(`songs/${song.id}/timing`);
  } catch (error) {
    if (now === turn && $("#stage").hidden) now = null;
    else if (now === turn) leaveStage();
    return say(error.message);
  }
  if (now !== turn) return; // saiu ou trocou enquanto carregava
  turn.melody = api(`songs/${song.id}/melody`).catch(() => null); // sem melodia, só não há notas
  turn.melody.then((melody) => {
    if (melody) turn.lane = createLane($("#lane"), melody, 1); // 1: o stick não aguenta desenhar em dobro
  });
  turn.chorus = chorus(turn.timing.lines);
  const painted = paint(song);
  turn.poster = painted.then(() => now === turn && poster($("#poster"), song.art)); // o cartaz usa a cor já trocada
  load();
  await curtain(async () => {
    // o Android recebe as cores prontas: a cortina fechada espera por elas, sem travar se a capa demorar
    if (nativo.stage()) await Promise.race([painted, new Promise((done) => setTimeout(done, 1000))]);
    if (now === turn) showStage(turn);
  }, name);
  if (now !== turn) return;
  const seconds = leadIn(turn.timing);
  if (seconds) countdown(seconds, start);
  else start();
  tell();
}

function showStage({ song, name }) {
  if (!history.state?.stage) history.pushState({ stage: true }, "");
  $("#home").hidden = true;
  $("#next").hidden = true;
  $("#stage").hidden = false;
  halt(false);
  $("#songTitle").textContent = shortTitle(song.title, song.channel);
  $("#singer").textContent = name ? `${name} cantando` : artistName(song.channel);
  $("#sleeve").style.backgroundImage = song.art ? `url(${JSON.stringify(song.art)})` : "";
  $("#roll").lines = null;
  now.drawn = null;
  road(0);
  showAfter();
  showVoice();
  showNotes();
  if (nativo.stage()) openNative(now);
  showKeys(6000);
}

// de quem é a próxima vez, no alto do palco
function showAfter() {
  const entry = turns.find((t) => songs.some((s) => s.id === t.song_id));
  $("#after").replaceChildren(...(entry ? ["A seguir ", el("b", {}, entry.name)] : []));
}

function toHome() {
  stopWaiting();
  closeNext();
  clearTimeout(toneTimer);
  for (const player of players) {
    player.removeAttribute("src");
    player.load();
  }
  closeNative();
  now = null;
  shown = "";
  tell();
  curtain(() => {
    if (now) return; // já entrou outra
    $("#stage").hidden = true;
    document.body.classList.remove("nativo");
    $("#next").hidden = true;
    $("#home").hidden = false;
    $("#off").hidden = computer;
    showHome();
  });
}

const leaveStage = () => (history.state?.stage ? history.back() : toHome());
window.onpopstate = () => now && toHome();

function draw(index, nextIndex) {
  now.rows = rollLines($("#roll"), now.timing.lines, index, nextIndex);
}

function tick(stamp) {
  if (drawing) { // quem anima é o Android; aqui só se acerta o relógio e a voz que está muda
    setTimeout(tick, 200);
    follow();
    return clock();
  }
  requestAnimationFrame(tick);
  watchFrames(stamp);
  if (!now?.timing || !audio.src || $("#stage").hidden) return;
  follow();
  const t = audio.currentTime;
  const { line, next, count } = cue(now.timing, t);
  // a letra só aparece quando a contagem começa (ou já está cantando), não desde o play
  $("#roll").classList.toggle("wait", line < 0 && count == null);
  const key = `${line}:${next}`;
  if (key !== now.drawn) {
    now.drawn = key;
    draw(line, next);
    if (entered(now.chorus, now.last ?? -1, line)) burst($("#burst"));
    if (line >= 0) now.last = line;
  }
  const shownCount = String(count ?? "");
  if (!waiting) beat($("#count"), shownCount);
  // parada, a linha não se redesenha: cada quadro novo custa caro no Fire Stick
  if (notesOn && now.lane && !lite && t !== now.lined) {
    now.lined = t;
    now.lane(t, { sung: null, mic: false, accent: "#ffd66b" });
  }
  sweep(now.rows, t - now.timing.offset);
  if (now.timing.lines[next]) approach($("#roll"), next, now.timing.lines[next].start - (t - now.timing.offset));
  road(t / audio.duration);
}

for (const player of players) {
  player.onended = () => player === audio && finish();
  player.onplay = () => {
    halt(false);
    if (player === audio) tell();
  };
  player.onpause = () => player === audio && now && tell();
  player.onerror = () => {
    if (player !== audio || !now || !player.getAttribute("src")) return;
    say("Essa música ainda não tem o áudio da TV. Ligue o computador e espere um pouco.", { error: true });
    leaveStage();
  };
}

function toggle() {
  if (waiting) {
    stopWaiting();
    return start();
  }
  if (audio.paused) return start();
  pause();
  halt(true);
}

let notesOn = localStorage.getItem("notes") !== "0";
const showNotes = () => {
  $("#lane").hidden = !notesOn;
  $("#lane").width = 0; // limpa o desenho da música anterior
};

function toggleNotes() {
  notesOn = !notesOn;
  localStorage.setItem("notes", notesOn ? "1" : "0");
  showNotes();
  report();
  say(notesOn ? "Linha de afinação ligada" : "Linha de afinação desligada", { ms: 1800 });
}

const voiceDots = () => Object.keys(MODES).indexOf(mode) + 1;
const showVoice = () => ($("#voice").textContent = MODES[mode]);

// a dica de controles aparece ao começar e a cada tecla, e some sozinha
let hintTimer;
function showKeys(ms = 4000) {
  if (drawing) return nativo.stage().keys(ms);
  $("#keys").classList.add("on");
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => $("#keys").classList.remove("on"), ms);
}

// o celular escolhe o modo direto; a troca é sempre para o seguinte, que já está tocando mudo
let wantedMode = null;
function askMode(kind) {
  wantedMode = kind;
  if (kind !== mode) nextMode();
}

function nextMode() {
  if (switching) return;
  switching = true;
  mode = after(mode);
  localStorage.setItem("mode", mode);
  [audio, shadow] = [shadow, audio];
  if (Math.abs(audio.currentTime - shadow.currentTime) > 0.15 || audio.paused) audio.currentTime = shadow.currentTime;
  audio.playbackRate = speed / 100;
  if (!shadow.paused) audio.play().catch(() => {});
  const from = audio.volume;
  let step = 0;
  fading = setInterval(() => {
    step += 1;
    audio.volume = Math.min(1, from + ((1 - from) * step) / 8);
    shadow.volume = Math.max(0, 1 - audio.volume);
    if (step < 8) return;
    clearInterval(fading);
    switching = false;
    // o que ficou mudo já se prepara para o modo seguinte
    source(shadow, after(mode));
    shadow.currentTime = audio.currentTime;
    if (!audio.paused) shadow.play().catch(() => {});
    if (wantedMode && wantedMode !== mode) nextMode();
    else wantedMode = null;
  }, 25);
  showVoice();
  tell();
  say(MODES[mode], { dots: voiceDots(), ms: 1800 });
}

function jump(seconds) {
  if (waiting) return; // ainda nem começou
  for (const player of players) player.currentTime = Math.max(0, player.currentTime + seconds);
  tell();
  say(seconds < 0 ? "Voltou 5 s" : "Avançou 5 s", { icon: seconds < 0 ? "back" : "forward", ms: 1400 });
}
const rewind = () => jump(-5);
const forward = () => jump(5);

function move(step) {
  const buttons = [...document.querySelectorAll("#list button")];
  const at = buttons.indexOf(document.activeElement);
  buttons[Math.min(buttons.length - 1, Math.max(0, at + step))]?.focus({ preventScroll: true });
}

$("#chosen").onclick = () => $("#list .at button")?.click();
onresize = () => now && (now.drawn = null);

const STAGE_KEYS = { Enter: toggle, " ": toggle, MediaPlayPause: toggle, ArrowLeft: rewind, MediaRewind: rewind, ArrowRight: forward, MediaFastForward: forward, MediaTrackNext: forward, ArrowUp: nextMode, ArrowDown: toggleNotes, Escape: leaveStage, Backspace: leaveStage, GoBack: leaveStage };
const HOME_KEYS = { ArrowUp: () => move(-1), ArrowDown: () => move(1), ArrowRight: () => turnOrder(1), ArrowLeft: () => turnOrder(-1) };

const TONES = [0, 1, 2, 3, 4, -4, -3, -2, -1]; // a ordem do botão ≡

document.onkeydown = (event) => {
  const menu = event.key === "ContextMenu" || event.keyCode === 82 || event.key === "m"; // o botão ≡ do controle
  if (upcoming) {
    event.preventDefault();
    if (event.key === "Enter" || event.key === " ") startNext();
    else if (STAGE_KEYS[event.key] === leaveStage) leaveStage();
    return;
  }
  if (menu) return now ? askTone(TONES[(TONES.indexOf(wantedTone) + 1) % TONES.length]) : toggleFavorite();
  if (now) showKeys();
  const action = (now ? STAGE_KEYS : HOME_KEYS)[event.key];
  if (!action) return;
  event.preventDefault();
  if (!event.repeat || event.key.startsWith("Arrow") && !now) action();
};

// fetch sem rede dá "Failed to fetch": em português e sem alarde
const why = (error) => (error instanceof TypeError ? "Sem contato com o karaokê. Tentando de novo…" : error.message);
setInterval(() => refresh().catch((error) => say(why(error), { error: true })), 4000);
refresh().catch((error) => say(why(error)));
tick();
