import { SINGERS } from "./singers.js";

// Corrigir a letra marcada, frase por frase: o texto e a hora em que entra. Serve ao PC e ao celular.

// Monta as frases salvas a partir das linhas editadas ({ start, end, text, old }).
export function rebuild(rows) {
  return rows
    .filter((row) => row.text.trim())
    .map(({ start, end, text, old, singers }) => {
      // "ouvida" diz com que texto e tempo a voz já foi ouvida; se mudaram, o servidor percebe e ouve de novo
      const who = { ...(singers?.length && { singers: [...singers] }), ...(old?.ouvida && { ouvida: old.ouvida }) };
      const clean = text.trim();
      const from = Math.max(0, start);
      const parts = clean.split(/\s+/);
      // mover leva as palavras junto; mudar a duração estica ou encolhe cada uma
      const stretch = old && old.end > old.start ? Math.max(0.3, end - start) / (old.end - old.start) : 1;
      const move = (t) => from + (t - old.start) * stretch;
      const moved = old?.words.map((w) => ({ ...w, start: move(w.start), end: move(w.end) }));
      if (old && clean === old.text) return { text: clean, start: from, end: move(old.end), words: moved, ...who };
      // mesma quantidade de palavras: só o texto muda, a sincronia de cada uma fica
      let words = moved?.length === parts.length && moved.map((w, i) => ({ ...w, text: (i ? " " : "") + parts[i] }));
      const to = Math.max(from + 0.3, words ? words.at(-1).end : end);
      if (!words) {
        const total = parts.join("").length;
        let at = from;
        words = parts.map((part, i) => {
          const word = { text: (i ? " " : "") + part, start: at, end: at + ((to - from) * part.length) / total, probability: 1 };
          at = word.end;
          return word;
        });
      }
      return { text: clean, start: from, end: to, words, ...who };
    })
    .sort((a, b) => a.start - b.start);
}

// "1:23,4" ou "83.4" em segundos; null se não for um horário
export function seconds(text) {
  const found = /^\s*(?:(\d+):)?(\d+(?:[.,]\d+)?)\s*$/.exec(text);
  return found ? Number(found[1] ?? 0) * 60 + Number(found[2].replace(",", ".")) : null;
}

const make = (tag, props, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const button = (text, onclick, label) => make("button", { type: "button", textContent: text, onclick, ariaLabel: label ?? text });
const clock = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

const fit = (box) => {
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + box.offsetHeight - box.clientHeight}px`;
};

export async function editLyrics({ id, title, api }) {
  const timing = await api(`songs/${id}/timing`);
  const audio = new Audio(`/api/songs/${id}/audio/guia?v=2`);
  let playing = null; // a frase que está tocando
  let after = 0;
  // lido a cada quadro: o "ontimeupdate" só avisa 4 vezes por segundo e passava do ponto
  const watch = () => {
    if (audio.paused) return;
    if (audio.currentTime >= playing.end + timing.offset + after) audio.pause();
    else requestAnimationFrame(watch);
  };
  // sem folga toca exatamente o recorte; com folga dá para marcar uma entrada que está errada
  const listen = async (row, slack = 0) => {
    audio.pause();
    playing = row;
    after = slack * 2;
    audio.currentTime = Math.max(0, row.start + timing.offset - slack);
    await audio.play().catch(() => {});
    watch();
  };
  let changed = false;
  const list = make("ol", {});
  const status = make("p", { role: "status" });

  function item(row) {
    const li = make("li", {});
    const length = () => row.end - row.start;
    const field = (label, edge, set) => {
      const input = make("input", { className: "time", inputMode: "decimal", ariaLabel: `${label} em` });
      const show = () => (input.value = clock(row[edge] + timing.offset));
      input.onchange = () => {
        const typed = seconds(input.value);
        if (typed !== null) set(typed - timing.offset);
        else show();
      };
      return { input, show };
    };
    const refresh = () => {
      changed = true;
      begin.show();
      finish.show();
    };
    // entrada: leva a frase inteira; saída: muda só a duração
    const setStart = (value) => {
      const keep = length();
      row.start = Math.max(0, value);
      row.end = row.start + keep;
      refresh();
    };
    const setEnd = (value) => {
      row.end = Math.max(row.start + 0.3, value);
      refresh();
    };
    const begin = field("Entra", "start", setStart);
    const finish = field("Sai", "end", setEnd);
    const here = (set) => () => {
      if (playing !== row || !audio.currentTime) status.textContent = "Toque \"▶ com folga\" nesta frase e aperte \"aqui\" na hora certa.";
      else set(audio.currentTime - timing.offset);
    };
    const step = (set, edge, by) => button(`${by > 0 ? "+" : "−"}${String(Math.abs(by)).replace(".", ",")}`,
      () => set(row[edge] + by), `${by > 0 ? "Mais tarde" : "Mais cedo"} ${Math.abs(by)} segundo`);
    // caixa que cresce: frase comprida aparece inteira, em quantas linhas precisar
    const input = make("textarea", { value: row.text, rows: 1, maxLength: 300, ariaLabel: "Frase" });
    input.oninput = () => {
      row.text = input.value = input.value.replace(/\n+/g, " ");
      fit(input);
      changed = true;
    };
    const play = button("▶", () => {
      if (playing === row && !audio.paused) audio.pause();
      else listen(row);
    }, "Ouvir só o trecho marcado, ou parar");
    // quem canta: um cantor pinta a frase, mais de um mistura as cores
    const dots = SINGERS.map(({ name, color }, i) => {
      const dot = make("button", { type: "button", className: "dot", ariaLabel: `Cantor ${name}` });
      dot.style.setProperty("--dot", `var(--singer-${i}, ${color})`);
      const paint = () => dot.setAttribute("aria-pressed", String(row.singers.includes(i)));
      dot.onclick = () => {
        row.singers = row.singers.includes(i) ? row.singers.filter((n) => n !== i) : [...row.singers, i].sort();
        changed = true;
        paint();
      };
      paint();
      return dot;
    });
    li.append(
      make("div", {}, play, input),
      make("div", { className: "who" }, make("span", { textContent: "Canta" }), ...dots),
      make("div", { className: "timing" }, make("span", { textContent: "Entra" }), begin.input,
        step(setStart, "start", -1), step(setStart, "start", -0.1), step(setStart, "start", 0.1), step(setStart, "start", 1),
        button("aqui", here(setStart), "Entra no ponto que está tocando"),
        button("▶ com folga", () => listen(row, 2), "Tocar com 2 segundos antes e 4 depois, para marcar")),
      make("div", { className: "timing" }, make("span", { textContent: "Sai" }), finish.input,
        step(setEnd, "end", -0.1), step(setEnd, "end", 0.1), button("aqui", here(setEnd), "Sai no ponto que está tocando"),
        button("+ frase", () => {
          const added = { start: row.end, end: row.end + 2, text: "", singers: [...row.singers] };
          rows.splice(rows.indexOf(row) + 1, 0, added);
          li.after(item(added));
          li.nextSibling.querySelector("textarea").focus();
        }, "Nova frase depois desta"),
        button("apagar", () => {
          rows.splice(rows.indexOf(row), 1);
          changed = true;
          li.remove();
        })));
    // os controles de tempo só aparecem na frase escolhida
    const select = () => {
      list.querySelector(".sel")?.classList.remove("sel");
      li.classList.add("sel");
    };
    li.addEventListener("focusin", select);
    li.addEventListener("click", () => li.isConnected && select());
    begin.show();
    finish.show();
    return li;
  }

  const rows = timing.lines.map((line) => ({ start: line.start, end: line.end, text: line.text, singers: [...(line.singers ?? [])], old: line }));
  list.append(...rows.map(item));

  const dialog = make("dialog", { id: "editor" });
  const close = () => {
    if (changed && !confirm("Sair sem salvar?")) return;
    audio.pause();
    dialog.close();
    dialog.remove();
  };
  const back = async () => {
    if (!confirm("Voltar à versão anterior desta letra? O que está agora se perde.")) return;
    try {
      await api(`songs/${id}/timing/voltar`, "POST");
      changed = false;
      close();
      await editLyrics({ id, title, api });
    } catch (error) {
      status.textContent = error.message;
    }
  };
  const save = async ({ target }) => {
    target.disabled = true; // clique duplo
    try {
      status.textContent = "Salvando…";
      const sent = await api(`songs/${id}/timing`, "PUT", { source: timing.source, offset: timing.offset, lines: rebuild(rows) });
      changed = false;
      target.disabled = false;
      if (sent?.ouvindo) status.textContent = "Salvo. Acertando o tempo das palavras pela voz… pode fechar, isso continua sozinho.";
      // no máximo 3 minutos: o computador pode estar ocupado com outra música
      for (let i = 0; i < 60 && sent?.ouvindo && dialog.isConnected; i++) {
        await new Promise((next) => setTimeout(next, 3000));
        if (!(await api(`songs/${id}/timing/ouvindo`).catch(() => ({}))).ouvindo) break;
      }
      if (dialog.isConnected && !changed) close();
    } catch (error) {
      target.disabled = false;
      status.textContent = error.message;
    }
  };
  dialog.oncancel = (event) => {
    event.preventDefault();
    close();
  };
  dialog.append(
    make("header", {}, make("h2", { textContent: title }), button("Salvar", save), button("Fechar", close)),
    status, list, button("Voltar à versão anterior", back));
  document.body.append(dialog);
  dialog.showModal();
  list.querySelectorAll("textarea").forEach(fit);
}
