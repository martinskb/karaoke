// Aviso curto, igual no PC e na TV: uma pílula que desliza, some sozinha e nunca aparece em duplicata.
const ICONS = {
  info: '<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 11v6M12 7.5v.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
  alert: '<path d="M12 3 2.5 20h19z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M12 10v5M12 17.5v.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
  back: '<path d="M12 5V2L7 6.5l5 4.5V8a5 5 0 1 1-5 5H5a7 7 0 1 0 7-8z" fill="currentColor"/>',
  forward: '<path d="M12 5V2l5 4.5L12 11V8a5 5 0 1 0 5 5h2a7 7 0 1 1-7-8z" fill="currentColor"/>',
  voice: '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
};

let box;
let timer;

function build() {
  box = document.createElement("div");
  box.id = "toast";
  box.setAttribute("role", "status");
  box.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"></svg><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="txt"></span>';
  document.body.append(box);
  return box;
}

// dots: de 1 a 3 pontos acesos (quantas vozes estão tocando); texto vazio esconde o aviso
export function toast(text, { icon = "info", dots = 0, error = false, ms = error ? 6000 : 2600 } = {}) {
  box ??= build();
  clearTimeout(timer);
  if (!text) return box.classList.remove("show");
  box.querySelector(".ico").innerHTML = ICONS[error ? "alert" : icon] ?? ICONS.info;
  box.querySelector(".txt").textContent = text;
  box.dataset.dots = String(dots);
  box.classList.toggle("error", error);
  box.classList.add("show");
  timer = setTimeout(() => box.classList.remove("show"), ms);
}
