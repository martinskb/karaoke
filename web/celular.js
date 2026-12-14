import { paletteFrom } from "./palette.js";
import { shortTitle } from "./title.js";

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
  $("#results").replaceChildren(...[1, 2, 3].map(() => el("li", { className: "skeleton", ariaHidden: "true" })));
  let found = [];
  try {
    found = await api(`search?q=${encodeURIComponent(q)}`);
  } finally {
    $("#results").replaceChildren(...found.map((video) => {
      const add = el("button", { type: "button" }, "Baixar");
      add.onclick = async () => {
        add.disabled = true;
        try {
          const { item } = await api("queue", "POST", { song_id: video.id, name: localStorage.getItem("name"), language });
          $("#results").replaceChildren();
          say(item === null ? "Essa já está pronta. É só escolher na TV." : "Baixando. Quando terminar, aparece na TV.");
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

// a capa do que está baixando pinta a página
let painted;
async function paint(art) {
  if (art === painted) return;
  painted = art;
  $("#art").style.backgroundImage = art ? `url(${JSON.stringify(art)})` : "";
  const found = art && (await paletteFrom(art));
  if (art !== painted || !found) return;
  document.documentElement.style.setProperty("--accent", found.accent);
  document.documentElement.style.setProperty("--hue", found.accent.match(/\d+/)[0]);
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
let fixable = "", songsToFix = [];
function listFixable() {
  const term = $("#filter").value.trim().toLowerCase();
  const shownSongs = songsToFix.filter(({ title }) => title.toLowerCase().includes(term));
  $("#fixEmpty").hidden = shownSongs.length > 0;
  $("#fixEmpty").textContent = songsToFix.length ? "Nenhuma música com esse nome." : "Nenhuma música pronta ainda.";
  $("#fixable").replaceChildren(...shownSongs.map(({ id, title }) => {
    const open = el("button", { type: "button", className: "quiet" }, "Corrigir");
    open.onclick = async () => (await import("./editor.js")).editLyrics({ id, title, api }).catch((e) => say(e.message, true));
    return el("li", {}, el("span", {}, el("b", {}, shortTitle(title))), open);
  }));
}
$("#filter").oninput = listFixable;
async function showFixable() {
  const songs = await api("editaveis");
  const next = JSON.stringify(songs);
  if (next === fixable) return;
  fixable = next;
  songsToFix = songs;
  listFixable();
}
async function refresh() {
  if ($("#room").hidden) return;
  const [queue, { computer }] = await Promise.all([api("queue"), api("status")]);
  await showFixable();
  $("#off").hidden = computer;
  const next = JSON.stringify([queue, computer]);
  if (next === shown) return;
  shown = next;
  paint(queue[0]?.art);
  $("#queue").replaceChildren(...queue.map((entry) => {
    const who = entry.mine ? "você" : entry.name;
    const text = !computer && !DONE.includes(entry.state) ? "espera o computador ligar" : STATES[entry.state] ?? entry.state;
    const kind = entry.state === "pronta" ? "done" : ["erro", "sem_letra"].includes(entry.state) ? "bad" : "";
    const row = el("li", {},
      el("img", { className: "cover", alt: "", src: entry.art || "icone.svg" }),
      el("span", {}, el("b", {}, shortTitle(entry.title)), el("small", {}, `${who} · `, el("span", { className: `chip ${kind}` }, text))));
    if (entry.mine) {
      const out = el("button", { type: "button", className: "quiet" }, "Tirar");
      out.onclick = () => api(`queue/${entry.item}`, "DELETE").then(refresh);
      row.append(out);
    }
    return row;
  }));
  $("#queueEmpty").hidden = queue.length > 0;
  $("#badge").hidden = !queue.length;
  $("#badge").textContent = queue.length;
}

enter();
setInterval(() => refresh().catch((error) => say(error.message, true)), 3000);
