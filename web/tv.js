// Tela da TV: letra grande e quatro setas.
import { paletteFrom } from "./palette.js";
import { createLane } from "./lane.js";
import { cue, fill, leadIn, approach, rollLines } from "./sync.js";
import { artistName, shortTitle } from "./title.js";
import { toast } from "./toast.js";

const $ = (selector) => document.querySelector(selector);
const screen = new URLSearchParams(location.search).get("tela") ?? "";
// o modo atual e o próximo tocam juntos, um mudo: trocar de modo vira só uma troca de volume
const players = document.querySelectorAll("audio");
let [audio, shadow] = players; // audio é o que se ouve e marca o tempo
const STATES = { fila: "na fila de preparo", baixando: "baixando", separando: "separando vozes", analisando: "ouvindo a melodia", alinhando: "marcando a letra", sem_letra: "sem letra", erro: "deu erro" };

let songs = [];
let queue = [];
let computer = true;
let now = null; // { song, timing, drawn, filling }
let waiting = null; // contagem antes do play
const MODES = { tv: "Só o instrumental", apoio: "Com vocais de apoio", guia: "Original, com a voz" };
let mode = localStorage.getItem("mode");
if (!MODES[mode]) mode = "tv";
let switching = false;
let shown = "";

function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const say = (text, options) => toast(text, options);

// modo leve: se o aparelho não acompanha, a TV larga os enfeites sozinha. ?leve=1 força, ?leve=0 desfaz
const wanted = new URLSearchParams(location.search).get("leve");
if (wanted !== null) localStorage.setItem("lite", wanted === "1" ? "1" : "0");
let lite = localStorage.getItem("lite") === "1";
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
    localStorage.setItem("lite", "1");
    document.body.classList.add("lite");
    say("Modo leve ligado: sem enfeites para a música rodar solta", { icon: "info" });
  }
}

async function api(path, method = "GET") {
  const joint = path.includes("?") ? "&" : "?";
  const response = await fetch(`/api/${path}${joint}tela=${encodeURIComponent(screen)}`, { method });
  if (response.status === 403) throw new Error("A TV perdeu o acesso. Feche e abra o app de novo.");
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? "O karaokê não respondeu.");
  return response.json();
}

let painted;
async function paint(art) {
  if (art === painted) return;
  painted = art;
  const url = art ? `url(${JSON.stringify(art.replace("600x600bb", "1200x1200bb"))})` : "";
  $("#art").style.backgroundImage = url;
  $("#sleeve").style.backgroundImage = url;
  const found = art && (await paletteFrom(art));
  if (art !== painted) return;
  // cores dos cantores tiradas da capa (usadas só nos visuais novos, que definem --singer-N)
  (found?.hues ?? [210, 350, 140, 45, 275, 25]).forEach((h, i) => document.documentElement.style.setProperty(`--sh${i}`, h));
  // a marca fica: âmbar de abajur nos destaques; a capa tinge o verde (matiz) e o brilho
  document.documentElement.style.setProperty("--hue", found ? found.accent.match(/\d+/)[0] : "168");
}

function feature(song) {
  if (now) return;
  $("#title").textContent = song ? shortTitle(song.title, song.channel) : "Lá em casa";
  $("#artist").textContent = song ? artistName(song.channel) : "Peça a primeira música pelo celular.";
  paint(song?.art);
}

// "9 de 16" e o esmaecido nas pontas mostram que a lista continua
function showPlace(button) {
  const buttons = [...document.querySelectorAll("#list button")];
  $("#place").textContent = buttons.length > 1 ? `${buttons.indexOf(button) + 1} de ${buttons.length}` : "";
  const list = $("#list");
  list.style.setProperty("--fade-top", list.scrollTop > 2 ? "6vh" : "0px");
  list.style.setProperty("--fade-bottom", list.scrollTop + list.clientHeight < list.scrollHeight - 2 ? "6vh" : "0px");
}

// título cortado: depois de uma pausa ele rola sozinho até o fim. Um elemento só, só transform
let marquee;
let marqueeTimer;
function scrollTitle(button) {
  stopTitle();
  if (lite) return;
  const title = button.querySelector("b");
  const text = title.firstChild;
  const hidden = text.offsetWidth - title.clientWidth;
  if (hidden <= 0) return;
  marqueeTimer = setTimeout(() => {
    title.style.textOverflow = "clip";
    text.style.display = "inline-block"; // transform só vale em caixa de bloco
    marquee = text.animate([{ transform: "none" }, { transform: `translateX(-${hidden + 8}px)` }],
      { duration: Math.max(1500, hidden * 18), easing: "linear", fill: "forwards" });
  }, 900);
}

function stopTitle() {
  clearTimeout(marqueeTimer);
  marquee?.cancel();
  marquee = null;
  document.querySelectorAll("#list b").forEach((b) => {
    b.style.textOverflow = "";
    b.firstChild.style.display = "";
  });
}

function row(key, song, label, detail, action) {
  const button = el("button", { type: "button" }, el("b", {}, el("span", {}, label)), el("small", {}, detail));
  button.dataset.key = key;
  button.onfocus = () => {
    feature(song);
    button.scrollIntoView({ block: "nearest" });
    showPlace(button);
    scrollTitle(button);
  };
  button.onblur = stopTitle;
  button.onclick = action;
  return el("li", {}, button);
}

function showHome() {
  const next = JSON.stringify([songs, queue]);
  if (next === shown) return;
  shown = next;
  const held = document.activeElement?.dataset?.key;
  const rows = [];
  for (const song of songs.filter((s) => s.state === "pronta").reverse()) {
    rows.push(row(song.id, song, shortTitle(song.title, song.channel), artistName(song.channel), () => play(song)));
  }
  $("#list").replaceChildren(...rows);
  const buttons = [...document.querySelectorAll("#list button")];
  const chosen = buttons.find((b) => b.dataset.key === held) ?? buttons[0];
  chosen?.focus();
  chosen?.onfocus(); // sem o foco da janela o evento não dispara
  if (!chosen) $("#place").textContent = "";
  if (!rows.length) feature(null);
  $("#queue").replaceChildren(...queue.map((entry) => {
    const state = computer ? STATES[entry.state] ?? entry.state : "espera o computador";
    return el("li", {}, shortTitle(entry.title), el("small", {}, `${entry.name}, ${state}`));
  }));
  $("#downloading").hidden = !queue.length;
}

async function refresh() {
  let room, status;
  [songs, queue, status, room] = await Promise.all([api("songs"), api("queue"), api("status"), api("room")]);
  computer = status.computer;
  $("#off").hidden = computer || !!now;
  if (room && !room.open && !room.off) room = await api("room", "POST");
  $("#invite").hidden = !room?.open;
  if (room?.open && $("#qr").src !== room.qr) $("#qr").src = room.qr;
  else showHome();
}

function stopWaiting() {
  clearInterval(waiting);
  waiting = null;
  $("#count").textContent = "";
}

function countdown(seconds, then) {
  stopWaiting();
  let left = seconds;
  $("#count").textContent = left;
  waiting = setInterval(() => {
    left -= 1;
    $("#count").textContent = left;
    if (left <= 0) {
      stopWaiting();
      then();
    }
  }, 1000);
}

function start() {
  audio.play().catch(() => ($("#paused").hidden = false)); // navegador pode exigir um OK antes do som
  shadow.play().catch(() => {});
}

const pause = () => players.forEach((player) => player.pause());

const after = (kind) => {
  const kinds = Object.keys(MODES);
  return kinds[(kinds.indexOf(kind) + 1) % kinds.length];
};

function source(player, kind) {
  player.src = `/api/songs/${now.song.id}/audio/${kind}?v=2&tela=${encodeURIComponent(screen)}`;
  player.volume = player === audio ? 1 : 0;
  player.playbackRate = 1;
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
  const rate = Math.abs(behind) < 0.02 ? 1 : 1 + Math.max(-0.05, Math.min(0.05, Math.round(behind * 100) / 100));
  if (shadow.playbackRate !== rate) shadow.playbackRate = rate;
}

async function play(song) {
  const turn = { song, drawn: null, filling: [] };
  now = turn;
  try {
    turn.timing = await api(`songs/${song.id}/timing`);
  } catch (error) {
    if (now === turn) now = null;
    return say(error.message);
  }
  if (now !== turn) return; // saiu ou trocou enquanto carregava
  if (!history.state?.stage) history.pushState({ stage: true }, "");
  $("#home").hidden = true;
  $("#stage").hidden = false;
  $("#off").hidden = true;
  $("#paused").hidden = true;
  document.body.classList.add("playing");
  $("#songTitle").textContent = shortTitle(song.title, song.channel);
  $("#roll").replaceChildren();
  $("#roll").lines = null;
  $("#progress i").style.transform = "scaleX(0)";
  showVoice();
  showKeys(6000);
  paint(song.art);
  showNotes();
  api(`songs/${song.id}/melody`).then((melody) => {
    turn.lane = createLane($("#lane"), melody, 1); // 1: o stick não aguenta desenhar em dobro
  }).catch(() => {}); // sem melodia, só não há notas
  load();
  const seconds = leadIn(turn.timing);
  if (seconds) countdown(seconds, start);
  else start();
}

function toHome() {
  stopWaiting();
  for (const player of players) {
    player.removeAttribute("src");
    player.load();
  }
  now = null;
  shown = "";
  $("#stage").hidden = true;
  $("#home").hidden = false;
  document.body.classList.remove("playing");
  showHome();
}

const leaveStage = () => (history.state?.stage ? history.back() : toHome());
window.onpopstate = () => now && toHome();

function draw(index, nextIndex) {
  now.filling = rollLines($("#roll"), now.timing.lines, index, nextIndex);
}

function tick(stamp) {
  requestAnimationFrame(tick);
  watchFrames(stamp);
  if (!now?.timing || !audio.src) return;
  follow();
  const t = audio.currentTime;
  const { line, next, count } = cue(now.timing, t);
  // a letra só aparece quando a contagem começa (ou já está cantando), não desde o play
  $("#roll").classList.toggle("wait", line < 0 && count == null);
  const key = `${line}:${next}`;
  if (key !== now.drawn) {
    now.drawn = key;
    draw(line, next);
  }
  const shownCount = String(count ?? "");
  if (!waiting && $("#count").textContent !== shownCount) $("#count").textContent = shownCount;
  if (notesOn && now.lane && !lite) {
    const accent = "hsl(43 100% 71%)";
    now.lane(t, { sung: null, mic: false, accent });
  }
  for (const [span, item] of now.filling) span.style.setProperty("--p", `${fill(item, t - now.timing.offset) * 100}%`);
  if (now.timing.lines[next]) approach($("#roll"), next, now.timing.lines[next].start - (t - now.timing.offset));
  $("#progress i").style.transform = `scaleX(${Math.min(1, t / (audio.duration || 1))})`;
}

for (const player of players) {
  player.onended = () => player === audio && leaveStage();
  player.onplay = () => ($("#paused").hidden = true);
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
  $("#paused").hidden = false;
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
  say(notesOn ? "Linha de afinação ligada" : "Linha de afinação desligada", { ms: 1800 });
}

const voiceDots = () => Object.keys(MODES).indexOf(mode) + 1;
const showVoice = () => ($("#voice").dataset.n = String(voiceDots()));

// a dica de controles aparece ao começar e a cada tecla, e some sozinha
let hintTimer;
function showKeys(ms = 4000) {
  $("#keys").classList.add("on");
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => $("#keys").classList.remove("on"), ms);
}

function nextMode() {
  if (switching) return;
  switching = true;
  mode = after(mode);
  localStorage.setItem("mode", mode);
  [audio, shadow] = [shadow, audio];
  if (Math.abs(audio.currentTime - shadow.currentTime) > 0.15 || audio.paused) audio.currentTime = shadow.currentTime;
  audio.playbackRate = 1;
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
  }, 25);
  showVoice();
  say(MODES[mode], { dots: voiceDots(), ms: 1800 });
}

function jump(seconds) {
  if (waiting) return; // ainda nem começou
  for (const player of players) player.currentTime = Math.max(0, player.currentTime + seconds);
  say(seconds < 0 ? "Voltou 5 s" : "Avançou 5 s", { icon: seconds < 0 ? "back" : "forward", ms: 1400 });
}
const rewind = () => jump(-5);
const forward = () => jump(5);

function move(step) {
  const buttons = [...document.querySelectorAll("#list button")];
  const at = buttons.indexOf(document.activeElement);
  buttons[Math.min(buttons.length - 1, Math.max(0, at + step))]?.focus();
}

const STAGE_KEYS = { Enter: toggle, " ": toggle, MediaPlayPause: toggle, ArrowLeft: rewind, MediaRewind: rewind, ArrowRight: forward, MediaFastForward: forward, MediaTrackNext: forward, ArrowUp: nextMode, ArrowDown: toggleNotes, Escape: leaveStage, Backspace: leaveStage, GoBack: leaveStage };
const HOME_KEYS = { ArrowUp: () => move(-1), ArrowDown: () => move(1), ArrowRight: () => nextVisual(), ArrowLeft: () => nextVisual() };

// visuais da TV: setas esquerda/direita na lista trocam (ou V); "atual" é o desenho antigo
const VISUAIS = [["atual", "Atual"], ["abajur", "Abajur"], ["encarte", "Encarte"], ["barras", "Barras"], ["mix-a", "Barras com Luz"], ["mix-b", "Barras com Papel"]];
const setVisual = (v) => { document.body.dataset.visual = v; localStorage.setItem("visual", v); };
setVisual(new URLSearchParams(location.search).get("visual") || localStorage.getItem("visual") || "mix-b"); // Papel é o visual padrão
function nextVisual() {
  const at = VISUAIS.findIndex(([v]) => v === document.body.dataset.visual);
  const [v, name] = VISUAIS[(at + 1) % VISUAIS.length];
  setVisual(v);
  say(`Visual: ${name}`, { icon: "info" });
}

document.onkeydown = (event) => {
  if (event.key === "0") return setVisual("mix-b"); // volta ao Papel (padrão)
  if (event.key === "ContextMenu" || event.keyCode === 82 || event.key === "v") return nextVisual();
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
