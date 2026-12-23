import assert from "node:assert/strict";
import { test } from "node:test";
import { shortTitle } from "../web/title.js";

test("tira o jargão de vídeo do nome mostrado", () => {
  assert.equal(shortTitle('LiSA "ADAMAS" MUSiC CLiP ("Sword Art Online" Opening Theme Song)'), 'LiSA "ADAMAS"');
  assert.equal(shortTitle("Oasis - Wonderwall (Official Video)"), "Oasis - Wonderwall");
  assert.equal(shortTitle("Beyblade - Opening/Theme Song [4K 60FPS Remastered]"), "Beyblade - Opening/Theme Song");
  assert.equal(shortTitle("紅蓮華 【Official Music Video】"), "紅蓮華");
});

test("não sobra nada: fica o nome original", () => {
  assert.equal(shortTitle("(Everything I Do)"), "(Everything I Do)");
});

test("não repete o artista que já aparece ao lado", () => {
  assert.equal(shortTitle("Oasis - Wonderwall (Official Video)", "Oasis"), "Wonderwall");
  assert.equal(shortTitle("Charlie Brown Jr. – Lugar Ao Sol", "Charlie Brown Jr."), "Lugar Ao Sol");
  assert.equal(shortTitle("Oasis - Wonderwall", "Outro Canal"), "Oasis - Wonderwall");
});

test("tira o jargão de abertura dublada", () => {
  assert.equal(shortTitle("POKÉMON JOHTO Abertura Completa em Português"), "POKÉMON JOHTO Abertura");
  assert.equal(shortTitle("Pokémon XY&Z - Abertura em Português BR"), "Pokémon XY&Z - Abertura");
  assert.equal(shortTitle("Completamente Apaixonado"), "Completamente Apaixonado");
});
