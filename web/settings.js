// Auxílios que cada um liga ou desliga.
export const KEYS = ["guia", "ponteiro", "nota", "contagem", "proxima", "capa", "volumes", "sincronia", "trecho"];

const EXTRAS = ["sincronia", "trecho"]; // ferramentas de treino: só para quem liga em Ajustes

const preset = (on) => Object.fromEntries(KEYS.map((k) => [k, on(k)]));
export const PRESETS = {
  cantar: preset((k) => ["contagem", "proxima", "capa"].includes(k)),
  treino: preset(() => true),
};

export function load(storage) {
  let saved = null;
  try {
    saved = JSON.parse(storage.getItem("aids"));
  } catch {
    // salvo estragado: fica o padrão
  }
  return Object.fromEntries(KEYS.map((k) => [k, typeof saved?.[k] === "boolean" ? saved[k] : !EXTRAS.includes(k)]));
}

export const save = (storage, settings) => storage.setItem("aids", JSON.stringify(settings));

export const presetOf = (settings) =>
  Object.keys(PRESETS).find((name) => KEYS.every((k) => PRESETS[name][k] === settings[k])) ?? null;
