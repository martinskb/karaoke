// Tela da TV: letra grande e quatro setas.
import { paletteFrom } from "./palette.js";
import { cue, fill, leadIn } from "./sync.js";
import { artistName, shortTitle } from "./title.js";

const $ = (selector) => document.querySelector(selector);
const screen = new URLSearchParams(location.search).get("tela") ?? "";
// as duas versões tocam juntas, uma muda: ligar a voz guia vira só uma troca de volume
const players = document.querySelectorAll("audio");
let [audio, shadow] = players; // audio é o que se ouve e marca o tempo
const STATES = { fila: "na fila de preparo", baixando: "baixando", separando: "separando vozes", analisando: "ouvindo a melodia", alinhando: "marcando a letra", sem_letra: "sem letra", erro: "deu erro" };
const WAIT = 10; // s antes de emendar a próxima

let songs = [];
let queue = [];
let computer = true;
let now = null; // { song, item, timing, drawn, filling }
let waiting = null; // contagem antes do play ou antes da próxima
let guide = localStorage.getItem("guide") === "1";
let shown = "";

function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

let quiet;
function say(text) {
  clearTimeout(quiet);
  $("#msg").textContent = text;
  quiet = setTimeout(() => ($("#msg").textContent = ""), 6000);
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
  $("#art").style.backgroundImage = art ? `url(${JSON.stringify(art)})` : "";
  const found = art && (await paletteFrom(art));
  if (art !== painted) return;
  const accent = found?.accent ?? "hsl(45 100% 65%)";
  document.documentElement.style.setProperty("--accent", accent);
  document.documentElement.style.setProperty("--hue", accent.match(/\d+/)[0]);
}

function feature(song) {
  if (now) return;
  $("#title").textContent = song ? shortTitle(song.title, song.channel) : "Karaokê";
  $("#artist").textContent = song ? artistName(song.channel) : "Peça a primeira música pelo celular.";
  paint(song?.art);
}

const ready = () => queue.filter((entry) => entry.state === "pronta" && entry.item !== now?.item);

function row(key, song, label, detail, action) {
  const button = el("button", { type: "button" }, el("b", {}, label), el("small", {}, detail));
  button.dataset.key = key;
  button.onfocus = () => {
    feature(song);
    button.scrollIntoView({ block: "nearest" });
  };
  button.onclick = action;
  return el("li", {}, button);
}

function showHome() {
  const next = JSON.stringify([songs, queue]);
  if (next === shown) return;
  shown = next;
  const held = document.activeElement?.dataset?.key;
  const rows = [];
  const [first] = ready();
  const turn = first && songs.find((s) => s.id === first.song_id);
  if (turn) rows.push(row("vez", turn, `Começar: ${first.name}`, shortTitle(turn.title, turn.channel), () => play(turn, first.item)));
  for (const song of songs.filter((s) => s.state === "pronta").reverse()) {
    rows.push(row(song.id, song, shortTitle(song.title, song.channel), artistName(song.channel), () => play(song)));
  }
  $("#list").replaceChildren(...rows);
  const buttons = [...document.querySelectorAll("#list button")];
  const chosen = buttons.find((b) => b.dataset.key === held) ?? buttons[0];
  chosen?.focus();
  chosen?.onfocus(); // sem o foco da janela o evento não dispara
  if (!rows.length) feature(null);
  $("#queue").replaceChildren(...queue.map((entry) => {
    const state = entry.state === "pronta" ? "" : `, ${computer ? STATES[entry.state] ?? entry.state : "espera o computador"}`;
    return el("li", {}, shortTitle(entry.title), el("small", {}, entry.name + state));
  }));
  if (!queue.length) $("#queue").replaceChildren(el("li", {}, "Ninguém na fila."));
}

function showUpNext() {
  const [entry] = ready();
  $("#upnext").textContent = entry ? `A seguir: ${entry.name}, ${shortTitle(entry.title)}` : "";
}

async function refresh() {
  let room, status;
  [songs, queue, status, room] = await Promise.all([api("songs"), api("queue"), api("status"), api("room")]);
  computer = status.computer;
  $("#off").hidden = computer || !!now;
  if (room && !room.open && !room.off) room = await api("room", "POST");
  $("#invite").hidden = !room?.open;
  if (room?.open && $("#qr").src !== room.qr) $("#qr").src = room.qr;
  if (now) showUpNext();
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

let fading;
function load() {
  clearInterval(fading);
  for (const player of [audio, shadow]) {
    const kind = (player === audio) === guide ? "guia" : "tv";
    player.src = `/api/songs/${now.song.id}/audio/${kind}?tela=${encodeURIComponent(screen)}`;
    player.volume = player === audio ? 1 : 0;
    player.playbackRate = 1;
  }
}

// o mudo persegue o que toca, mudando um pouco a velocidade, sem ninguém ouvir
function follow() {
  if (audio.paused || shadow.paused || audio.volume < 1) return;
  const behind = audio.currentTime - shadow.currentTime;
  if (Math.abs(behind) > 0.3) shadow.currentTime = audio.currentTime;
  const rate = Math.abs(behind) < 0.02 ? 1 : 1 + Math.max(-0.05, Math.min(0.05, Math.round(behind * 100) / 100));
  if (shadow.playbackRate !== rate) shadow.playbackRate = rate;
}

async function play(song, item = null, wait = 0) {
  const turn = { song, item, drawn: null, filling: [] };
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
  $("#current").textContent = "";
  $("#next").textContent = "";
  $("#progress i").style.width = "0";
  paint(song.art);
  showUpNext();
  load();
  const seconds = wait || leadIn(turn.timing);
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

// a vez acabou (terminou ou foi pulada): sai da fila e emenda a próxima pronta
async function advance(wait) {
  const turn = now;
  const done = turn?.item;
  stopWaiting();
  pause();
  if (done) await api(`queue/${done}`, "DELETE").catch(() => {});
  queue = queue.filter((entry) => entry.item !== done);
  if (now !== turn) return; // apertaram Voltar enquanto a vez saía da fila
  const [entry] = ready();
  const song = entry && songs.find((s) => s.id === entry.song_id);
  if (!song) return leaveStage();
  await play(song, entry.item, wait);
  if (wait) say(`Vez de ${entry.name}`);
}

const leaveStage = () => (history.state?.stage ? history.back() : toHome());
window.onpopstate = () => now && toHome();

function draw(index, nextIndex) {
  const line = now.timing.lines[index];
  const items = !line ? [] : line.words.length ? line.words : [line];
  now.filling = items.map((item) => [el("span", {}, item.text), item]);
  $("#current").replaceChildren(...(line ? now.filling.map(([span]) => span) : ["♪"]));
  $("#next").textContent = now.timing.lines[nextIndex]?.text ?? "";
}

function tick() {
  requestAnimationFrame(tick);
  if (!now?.timing || !audio.src) return;
  follow();
  const t = audio.currentTime;
  const { line, next, count } = cue(now.timing, t);
  const key = `${line}:${next}`;
  if (key !== now.drawn) {
    now.drawn = key;
    draw(line, next);
  }
  if (!waiting) $("#count").textContent = count ?? "";
  for (const [span, item] of now.filling) span.style.setProperty("--p", `${fill(item, t - now.timing.offset) * 100}%`);
  $("#progress i").style.width = `${(100 * t) / (audio.duration || 1)}%`;
}

for (const player of players) {
  player.onended = () => player === audio && advance(WAIT);
  player.onplay = () => ($("#paused").hidden = true);
  player.onerror = () => {
    if (player !== audio || !now || !player.getAttribute("src")) return;
    say("Essa música ainda não tem o áudio da TV. Ligue o computador e espere um pouco.");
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

function toggleGuide() {
  guide = !guide;
  localStorage.setItem("guide", guide ? "1" : "0");
  [audio, shadow] = [shadow, audio];
  if (Math.abs(audio.currentTime - shadow.currentTime) > 0.15 || audio.paused) audio.currentTime = shadow.currentTime;
  audio.playbackRate = 1;
  if (!shadow.paused) audio.play().catch(() => {});
  clearInterval(fading);
  const from = audio.volume;
  let step = 0;
  fading = setInterval(() => {
    step += 1;
    audio.volume = Math.min(1, from + ((1 - from) * step) / 8);
    shadow.volume = Math.max(0, 1 - audio.volume);
    if (step >= 8) clearInterval(fading);
  }, 25);
  say(guide ? "Voz guia ligada" : "Voz guia desligada");
}

function move(step) {
  const buttons = [...document.querySelectorAll("#list button")];
  const at = buttons.indexOf(document.activeElement);
  buttons[Math.min(buttons.length - 1, Math.max(0, at + step))]?.focus();
}

const STAGE_KEYS = { Enter: toggle, " ": toggle, MediaPlayPause: toggle, ArrowRight: () => advance(0), MediaTrackNext: () => advance(0), ArrowUp: toggleGuide, Escape: leaveStage, Backspace: leaveStage, GoBack: leaveStage };
const HOME_KEYS = { ArrowUp: () => move(-1), ArrowDown: () => move(1) };

document.onkeydown = (event) => {
  const action = (now ? STAGE_KEYS : HOME_KEYS)[event.key];
  if (!action) return;
  event.preventDefault();
  if (!event.repeat || event.key.startsWith("Arrow") && !now) action();
};

setInterval(() => refresh().catch((error) => say(error.message)), 4000);
refresh().catch((error) => say(error.message));
tick();
