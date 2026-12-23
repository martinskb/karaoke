import { paletteFrom } from "./palette.js";
import { artistName, shortTitle } from "./title.js";
import { clampSpeed, clampTone, toneName } from "./remote.js";
import "./rua.js";
import { personColor, progressBar, repaint } from "./faixa.js";
import { approach, cue, rollLines, sweep } from "./sync.js";

const $ = (selector) => document.querySelector(selector);
const STATES = {
  fila: "esperando para preparar", baixando: "baixando", separando: "separando a voz", analisando: "lendo a melodia",
  alinhando: "sincronizando a letra", sem_letra: "sem letra: avise no computador", erro: "deu erro ao preparar", pronta: "pronta",
};

const DONE = ["pronta", "sem_letra", "erro"];

// Texto de fora (títulos, nomes) só entra por textContent/append.
function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

let timer;
function say(text, stay) {
  $("#msg").textContent = text;
  clearTimeout(timer);
  if (!stay) timer = setTimeout(() => ($("#msg").textContent = ""), 5000);
}
addEventListener("unhandledrejection", (event) => say(event.reason?.message ?? "Algo deu errado"));

async function api(path, method = "GET", body) {
  const res = await fetch(`/api/${path}`, {
    method,
    headers: body && { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  }).catch(() => {
    throw new Error("Sem conexão com o karaokê.");
  });
  if (res.ok) return res.json();
  const { detail } = await res.json().catch(() => ({}));
  throw new Error(typeof detail === "string" ? detail : `Falhou (${res.status})`);
}

function enter() {
  const name = localStorage.getItem("name");
  $("#who").hidden = Boolean(name);
  $("#room").hidden = !name;
  if (name) {
    $("#hello").textContent = `Oi, ${name}. Que música?`;
    $("#initial").textContent = name[0].toUpperCase();
    $("#rename").style.background = personColor(name);
    refresh();
  }
}

$("#who").onsubmit = (event) => {
  event.preventDefault();
  const name = $("#name").value.trim();
  if (name) localStorage.setItem("name", name);
  enter();
};
$("#rename").onclick = () => {
  localStorage.removeItem("name");
  enter();
};

$("#search").onsubmit = async (event) => {
  event.preventDefault();
  const { q, language } = Object.fromEntries(new FormData(event.target));
  $("#readyBox").hidden = true;
  $("#results").replaceChildren(...[1, 2, 3].map(() => el("li", { className: "skeleton", ariaHidden: "true" })));
  let found = [];
  try {
    found = await api(`search?q=${encodeURIComponent(q)}`);
  } finally {
    if (!found.length) {
      $("#results").replaceChildren();
      $("#readyBox").hidden = false;
      say("Nada encontrado.");
    } else $("#results").replaceChildren(...found.map((video) => {
      if (songs.some((s) => s.id === video.id)) return readyRow(songs.find((s) => s.id === video.id));
      const add = el("button", { type: "button" }, "Baixar");
      add.onclick = async () => {
        add.disabled = true;
        try {
          const { item } = await api("queue", "POST", { song_id: video.id, name: localStorage.getItem("name"), language });
          clearSearch();
          say(item === null ? "Essa já está pronta. Toque em Cantar." : "Baixando. Quando terminar, é só tocar em Cantar.");
          if (item !== null) go("fila");
          await refresh();
        } finally {
          add.disabled = false;
        }
      };
      return el("li", {}, el("img", { className: "thumb", alt: "", src: `https://i.ytimg.com/vi/${encodeURIComponent(video.id)}/mqdefault.jpg` }),
        el("span", {}, el("b", {}, video.title), el("small", {}, video.channel, video.timed ? el("em", { className: "timed" }, " letra com tempo") : "")), add);
    }));
  }
};

function clearSearch() {
  $("#search [name=q]").value = "";
  $("#results").replaceChildren();
  $("#readyBox").hidden = false;
  listReady();
}

// ---------- prontas: digitar filtra, "Cantar" entra na vez ----------

let songs = [];
const matches = (song, term) => `${song.title} ${song.channel ?? ""}`.toLowerCase().includes(term.trim().toLowerCase());
const cover = (song) => el("img", { className: "cover", alt: "", loading: "lazy", src: song.art || "icone.svg",
  onerror() { this.onerror = null; this.src = "icone.svg"; } });

function readyRow(song) {
  const sing = el("button", { type: "button" }, "Cantar");
  sing.onclick = async () => {
    sing.disabled = true;
    try {
      await api("vez", "POST", { song_id: song.id, name: localStorage.getItem("name") });
      clearSearch();
      say("Você entrou na vez.");
      go("fila");
      await refresh();
    } finally {
      sing.disabled = false;
    }
  };
  return el("li", {}, cover(song), el("span", {}, el("b", {}, shortTitle(song.title, song.channel)), el("small", {}, artistName(song.channel))), sing);
}

function listReady() {
  const found = songs.filter((s) => matches(s, $("#search [name=q]").value)).reverse(); // mais nova primeiro
  $("#ready").replaceChildren(...found.map(readyRow));
  $("#readyEmpty").hidden = found.length > 0;
  $("#readyEmpty").textContent = songs.length ? "Nenhuma pronta com esse nome. Toque em Buscar para baixar." : "Nenhuma música pronta ainda.";
}
$("#search [name=q]").oninput = () => {
  $("#results").replaceChildren();
  $("#readyBox").hidden = false;
  listReady();
};

// ---------- controle da tela ----------

let live = null; // o que a tela do QR está tocando
const touch = (acao, valor) => api("palco", "POST", { acao, valor }).then(() => setTimeout(refresh, 400));
$("#livePause").onclick = () => touch("pausa");
for (const b of document.querySelectorAll("[data-voz]")) {
  b.onclick = () => {
    live.voz = Number(b.dataset.voz);
    showLive();
    return touch("voz", live.voz);
  };
}
$("#liveEnd").onclick = () => confirm("Encerrar a música que está tocando?") && touch("encerrar");
document.querySelectorAll("[data-step]").forEach((b) => (b.onclick = () => {
  const kind = b.dataset.step;
  live[kind] = (kind === "tom" ? clampTone : clampSpeed)(live[kind] + Number(b.dataset.by));
  showLive(); // já mostra: a tela confirma em seguida
  return touch(kind, live[kind]);
}));

function showLive() {
  $("#live").hidden = !live;
  if (!live) return;
  $("#liveTitle").textContent = shortTitle(live.title);
  $("#liveWho").textContent = live.nome ? `${live.nome} cantando` : "Cantando agora";
  $("#liveArt").src = live.art || "icone.svg";
  for (const b of document.querySelectorAll("[data-voz]")) b.setAttribute("aria-pressed", String(Number(b.dataset.voz) === live.voz));
  $("#livePause").textContent = live.pausado ? "Continuar" : "Pausar";
  $("#liveTone").textContent = toneName(live.tom).replace("Tom ", "");
  $("#liveSpeed").textContent = `${live.velocidade}%`;
}

// ---------- a frase da tela, aqui também ----------

let lyric = null; // { id, timing, drawn, rows }
let clock = { pos: 0, at: 0 }; // onde a música estava, e quando soubemos disso
const position = () => clock.pos + (live.pausado ? 0 : ((performance.now() - clock.at) / 1000) * (live.velocidade / 100));

async function follow(agora) {
  if (!agora) {
    lyric = null;
    return;
  }
  // diferença pequena é atraso da rede: a cor não dá soquinhos por causa dela
  if (!live || live.song_id !== agora.song_id || live.pausado !== agora.pausado || live.velocidade !== agora.velocidade || Math.abs(position() - agora.pos) > 0.35) clock = { pos: agora.pos, at: performance.now() };
  if (lyric?.id === agora.song_id) return;
  const mine = (lyric = { id: agora.song_id });
  const timing = await api(`songs/${agora.song_id}/timing`).catch(() => null);
  if (lyric !== mine) return;
  $("#roll").toggleAttribute("data-off", !timing?.lines.length); // sem letra, só os controles
  $("#roll").lines = null;
  if (timing?.lines.length) lyric.timing = timing;
}

function sing() {
  requestAnimationFrame(sing);
  if (!live || !lyric?.timing || document.body.dataset.tab !== "fila") return;
  const { timing } = lyric;
  const t = position();
  const { line, next } = cue(timing, t);
  const key = `${line}:${next}:${innerWidth}`;
  if (key !== lyric.drawn) {
    lyric.drawn = key;
    lyric.rows = rollLines($("#roll"), timing.lines, line, next);
  }
  sweep(lyric.rows, t - timing.offset);
  if (timing.lines[next]) approach($("#roll"), next, timing.lines[next].start - (t - timing.offset));
}
sing();

// a sua vez, na faixa âmbar do começo
function showMine(turns) {
  const before = turns.findIndex((t) => t.mine);
  $("#mine").hidden = before < 0;
  if (before < 0) return;
  $("#mineWhen").textContent = before === 0 ? "Você é a próxima voz" : before === 1 ? "Falta 1 antes de você" : `Faltam ${before} antes de você`;
  $("#mineArt").src = turns[before].art || "icone.svg";
  $("#mineTitle").textContent = shortTitle(turns[before].title, turns[before].channel);
}

function showTurns(turns) {
  showMine(turns);
  $("#turns").replaceChildren(...turns.map((entry) => {
    const row = el("li", {}, cover(entry), el("span", {}, el("b", {}, entry.mine ? "Você" : entry.name), el("small", {}, shortTitle(entry.title, entry.channel))));
    if (entry.mine) {
      const out = el("button", { type: "button", className: "quiet" }, "Sair");
      out.onclick = () => api(`vez/${entry.item}`, "DELETE").then(refresh);
      row.append(out);
    }
    return row;
  }));
  $("#turnsEmpty").hidden = turns.length > 0;
}

// a capa do que está tocando ou baixando pinta a página
let painted;
async function paint(song) {
  const look = `${song?.art} ${song?.cores}`;
  if (look === painted) return;
  painted = look;
  const found = await paletteFrom(song?.art, song?.cores);
  if (look === painted) repaint(found);
}

// abas: pedir, fila e letras
function go(tab) {
  document.body.dataset.tab = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.go === tab)));
  scrollTo(0, 0);
}
document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => go(b.dataset.go)));
let shown = "";
// todas as músicas prontas; o editor só é carregado na hora
let known = "";
function listFixable() {
  const shownSongs = songs.filter((s) => matches(s, $("#filter").value));
  $("#fixEmpty").hidden = shownSongs.length > 0;
  $("#fixEmpty").textContent = songs.length ? "Nenhuma música com esse nome." : "Nenhuma música pronta ainda.";
  $("#fixable").replaceChildren(...shownSongs.map(({ id, title, art, cores }) => {
    const open = el("button", { type: "button", className: "quiet" }, "Corrigir");
    open.onclick = async () => {
      await paint({ art, cores }); // as bolinhas dos cantores nas cores da música
      await (await import("./editor.js")).editLyrics({ id, title, api }).catch((e) => say(e.message, true));
    };
    return el("li", {}, el("span", {}, el("b", {}, shortTitle(title))), open);
  }));
}
$("#filter").oninput = listFixable;
function showSongs(list) {
  const next = JSON.stringify(list);
  if (next === known) return;
  known = next;
  songs = list;
  listFixable();
  listReady();
}
async function refresh() {
  if ($("#room").hidden || document.hidden) return;
  const [queue, turns, { computer, agora }, list] = await Promise.all([api("queue"), api("vez"), api("status"), api("editaveis")]);
  showSongs(list);
  $("#off").hidden = computer;
  follow(agora);
  const next = JSON.stringify([queue, turns, { ...agora, pos: 0 }, computer]);
  if (next === shown) return;
  shown = next;
  live = agora ?? null;
  showLive();
  showTurns(turns);
  paint(live ?? turns[0] ?? queue[0]);
  $("#queue").replaceChildren(...queue.map((entry) => {
    const who = entry.mine ? "você" : entry.name;
    const text = !computer && !DONE.includes(entry.state) ? "espera o computador ligar" : STATES[entry.state] ?? entry.state;
    const kind = ["erro", "sem_letra"].includes(entry.state) ? "bad" : "";
    const row = el("li", { className: "filling" }, progressBar(entry.state),
      el("img", { className: "cover", alt: "", src: entry.art || "icone.svg" }),
      el("span", {}, el("b", {}, shortTitle(entry.title)), el("small", {}, `${who}, `, el("span", { className: kind }, text))));
    if (entry.mine) {
      const out = el("button", { type: "button", className: "quiet" }, "Tirar");
      out.onclick = () => api(`queue/${entry.item}`, "DELETE").then(refresh);
      row.append(out);
    }
    return row;
  }));
  $("#downloads").hidden = !queue.length;
  $("#badge").hidden = !(queue.length + turns.length);
  $("#badge").textContent = queue.length + turns.length;
}

enter();
document.addEventListener("visibilitychange", () => refresh().catch(() => {}));
setInterval(() => refresh().catch((error) => say(error.message, true)), 3000);
