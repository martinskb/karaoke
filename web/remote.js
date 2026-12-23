// O celular como controle: a tela ouve os toques e conta o que está tocando. Igual na TV e no PC.
const rest = (ms) => new Promise((done) => setTimeout(done, ms));

// tela: nome da tela na rede ("" é o computador)
export async function listenRemote(tela, onTouch) {
  let n = -1;
  for (;;) {
    try {
      const got = await fetch(`/api/palco?n=${n}&tela=${encodeURIComponent(tela)}`);
      if (!got.ok) throw new Error(got.status);
      const { n: last, toques } = await got.json(); // a resposta demora de propósito: chega junto com o toque
      n = last;
      toques.forEach(onTouch);
    } catch {
      await rest(4000);
    }
  }
}

// Devolve uma função que conta o estado de agora (read), um aviso por vez e na ordem: o último é o que fica.
export function stageTeller(tela, read) {
  let timer;
  let sending = Promise.resolve();
  const send = () => fetch(`/api/palco/agora?tela=${encodeURIComponent(tela)}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(read() || { song_id: null }),
  }).catch(() => {}); // sem rede, o celular só fica sem os controles
  return () => {
    clearTimeout(timer);
    timer = setTimeout(() => (sending = sending.then(send)), 100);
  };
}

export const toneName = (tone) => (tone ? `Tom ${tone > 0 ? "+" : "−"}${Math.abs(tone)}` : "Tom original");
export const clampTone = (tone) => Math.max(-6, Math.min(6, tone));
export const clampSpeed = (speed) => Math.max(70, Math.min(120, speed));
