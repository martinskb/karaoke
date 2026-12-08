import { createPlayer } from "./player.js";
import { activeAt, fill, shiftFrom } from "./sync.js";

const $ = (selector) => document.querySelector(selector);
const STATES = {
  fila: "Na fila", baixando: "Baixando", separando: "Separando a voz", alinhando: "Sincronizando a letra", analisando: "Lendo a melodia",
  sem_letra: "Sem letra", pronta: "Pronta", erro: "Erro",
};
const ORIGINS = {
  palavra: "Sincronia palavra por palavra",
  linha: "Sincronia por linha (o alinhamento falhou)",
  espalhada: "Sincronia estimada: use Marcar",
};

// Texto de fora (títulos, letras) só entra por textContent/append.
function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
const button = (label, onclick) => el("button", { type: "button", onclick }, label);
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
  $("#results").replaceChildren(el("li", {}, "Buscando…"));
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
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(video.id)}?autoplay=1&start=${middle}&end=${middle + 5}`,
    }));
  };
  const add = async () => {
    await api("songs", "POST", { ...video, language });
    $("#results").replaceChildren();
    $("#preview").replaceChildren();
    await refresh();
  };
  return el("li", {}, el("span", {}, `${video.title} · ${video.channel} · ${minutes(video.duration)}`),
    button("Prévia", preview), button("Adicionar", add));
}

let shown = "";
async function refresh() {
  const songs = await api("songs");
  const next = JSON.stringify(songs);
  if (next === shown) return; // não rouba o foco do teclado à toa
  shown = next;
  $("#songs").replaceChildren(...songs.reverse().map(songRow));
  if (!songs.length) $("#songs").replaceChildren(el("li", {}, "Nenhuma ainda. Busque a primeira acima."));
}

function songRow(song) {
  const status = song.error ? `Erro: ${song.error}` : STATES[song.state];
  const row = el("li", {}, el("span", {}, `${song.title} · ${status}`));
  const idle = ["pronta", "sem_letra", "erro"].includes(song.state);
  if (song.state === "pronta") row.append(button("Cantar", () => sing(song)));
  if (song.state === "erro") row.append(button("Tentar de novo", () => api(`songs/${song.id}/retry`, "POST").then(refresh)));
  if (idle) {
    row.append(button("Trocar letra", () => openLyrics(song)), button("Apagar", async () => {
      if (!confirm(`Apagar "${song.title}"?`)) return;
      await api(`songs/${song.id}`, "DELETE");
      await refresh();
    }));
  }
  return row;
}

// ---------- letra ----------

let editing;
function openLyrics(song) {
  editing = song;
  $("#lyricsSearch").reset();
  $("#paste").reset();
  $("#candidates").replaceChildren();
  $("#lyricsLanguage").value = song.language;
  $("#lyrics").showModal();
}

async function useLyrics(choice) {
  await api(`songs/${editing.id}/lyrics`, "PUT", { ...choice, language: $("#lyricsLanguage").value });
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

async function sing(song) {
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
  say("");
  $("#songTitle").textContent = song.title;
  $("#art").style.backgroundImage = song.art ? `url(${JSON.stringify(song.art)})` : "";
  $("#origin").textContent = ORIGINS[timing.source];
  $("#seek").max = player.duration;
  for (const slider of document.querySelectorAll("[data-track]")) player.setVolume(slider.dataset.track, +slider.value);
  setMarking(false);
  drawMarks();
  $("#library").hidden = true;
  $("#stage").hidden = false;
  $("#play").focus();
  tick();
}

function leave() {
  cancelAnimationFrame(frame);
  player.close();
  player = null;
  if (document.fullscreenElement) document.exitFullscreen();
  $("#stage").hidden = true;
  $("#library").hidden = false;
}

function tick() {
  const now = player.position();
  const { line } = activeAt(timing, now);
  if (line !== drawn) {
    drawn = line;
    draw(line);
  }
  for (const [span, item] of filling) span.style.setProperty("--p", `${fill(item, now - timing.offset) * 100}%`);
  $("#seek").value = now;
  $("#time").textContent = `${minutes(now)} / ${minutes(player.duration)}`;
  $("#play").textContent = player.playing ? "Pausar" : "Tocar";
  frame = requestAnimationFrame(tick);
}

function draw(index) {
  const line = timing.lines[index];
  const items = !line ? [] : line.words.length ? line.words : [line];
  filling = items.map((item) => [el("span", {}, item.text), item]);
  $("#current").replaceChildren(...(line ? filling.map(([span]) => span) : ["♪"]));
  $("#next").textContent = timing.lines[index + 1]?.text ?? "";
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

const toggle = () => (player.playing ? player.pause() : player.play());

$("#back").onclick = leave;
$("#play").onclick = toggle;
$("#seek").oninput = (event) => player.seek(+event.target.value);
$("#earlier").onclick = () => nudge(-0.5);
$("#later").onclick = () => nudge(0.5);
$("#mark").onclick = () => setMarking($("#marks").hidden);
$("#full").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $("#stage").requestFullscreen());
for (const slider of document.querySelectorAll("[data-track]")) {
  slider.oninput = () => player.setVolume(slider.dataset.track, +slider.value);
}
addEventListener("keydown", (event) => {
  // em botão, o espaço já clica
  if (!player || event.code !== "Space" || event.target.closest("button")) return;
  event.preventDefault();
  toggle();
});

refresh();
setInterval(() => !$("#library").hidden && refresh(), 2000);
