# Karaokê, etapa 1: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Buscar uma música no YouTube, separar a voz na GPU e cantar no navegador com a letra sincronizada.

**Architecture:** Servidor FastAPI local com fila de um trabalho por vez; cada etapa de IA é um subprocesso. Cada música é uma pasta em `data/songs/<id>/`. Página sem build, com as três faixas num único `AudioContext`.

**Tech Stack:** Python 3.12 (uv), FastAPI, uvicorn, httpx, yt-dlp, audio-separator[gpu], stable-ts, pytest; HTML/CSS/JS em módulos ES; `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-08-karaoke-design.md`

Pontuação, melodia de referência e escolha de microfone são a etapa 2 e não entram aqui.

## Global Constraints
- Python `==3.12.*` via `uv`.
- Servidor ouve só em `127.0.0.1:8000`.
- Um trabalho de GPU por vez; separação e alinhamento rodam em subprocesso.
- GPU de 6 GB: alinhamento com `large-v3-turbo` em fp16, idioma informado (`pt` ou `en`).
- Sem banco de dados e sem build de frontend. Textos da interface em português.
- id de música = id do YouTube, validado por `^[A-Za-z0-9_-]{11}$` antes de virar caminho.
- Texto vindo de fora (títulos, letras) vai para a página só por `textContent`.
- Chamadas externas usam `User-Agent: karaoke-local/0.1`, sem dados pessoais.

## Review Focus
1. Servidor fechado no meio do processamento: ao voltar, retoma sem aproveitar arquivo pela metade (Task 7).
2. LRCLIB ou iTunes fora do ar: a música fica `sem_letra` ou sem capa, sem erro fatal (Task 7).
3. Mesma música adicionada duas vezes: uma pasta, um trabalho (Task 8).
4. Vídeo longo (álbum, live de horas): recusado acima de 15 min (Task 8).
5. Falta de VRAM ou modelo que não baixa: estado `erro` com a mensagem e botão de tentar de novo (Task 7).

## Estrutura
```
pyproject.toml  .gitignore
karaoke/__init__.py  __main__.py
karaoke/library.py   pastas e meta.json
karaoke/youtube.py   busca e download
karaoke/lyrics.py    LRCLIB, LRC, capa
karaoke/timing.py    decide qual sincronia usar (puro)
karaoke/gpu/__init__.py  separate.py  align.py
karaoke/jobs.py      fila
karaoke/app.py       API e arquivos estáticos
web/index.html  style.css  app.js  player.js  sync.js
tests/
```

## Tipos compartilhados
```
Line   = {"text": str, "start": float, "end": float, "words": [{"text": str, "start": float, "end": float, "probability": float}]}
Timing = {"source": "palavra"|"linha"|"espalhada", "offset": float, "lines": [Line]}
Meta   = {"id": str, "title": str, "channel": str, "duration": float, "language": "pt"|"en",
          "state": "fila"|"baixando"|"separando"|"alinhando"|"sem_letra"|"pronta"|"erro",
          "error": str|None, "lyrics": {"synced": str|None, "plain": str, "name": str}|None, "art": str|None}
```
Arquivos por música: `meta.json`, `source.<ext>`, `instrumental.flac`, `lead.flac`, `backing.flac`, `timing.json`.

---

### Task 1: Projeto e prova das bibliotecas

**Files:** Create `pyproject.toml`, `.gitignore` (`data/`, `.venv/`, `__pycache__/`, `models/`), `karaoke/__init__.py`.

- [ ] `git init` (a pasta ainda não é repositório).
- [ ] Criar `pyproject.toml` com as dependências do Tech Stack e rodar `uv sync`.
- [ ] Run: `uv run python -c "import torch, audio_separator, stable_whisper; print(torch.cuda.is_available())"` — Expected: `True`. Se as versões conflitarem, parar e relatar antes de separar ambientes.
- [ ] Run: `uv run audio-separator --list_models` — Expected: aparecem `model_bs_roformer_ep_317_sdr_12.9755.ckpt` e `mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt`. Anotar os nomes dos stems de cada um.
- [ ] Commit `chore: projeto e dependências`.

### Task 2: Biblioteca

**Files:** Create `karaoke/library.py`, `tests/test_library.py`.

**Produces:** `Library(root: Path)` com `dir(id) -> Path` (levanta `ValueError` se o id for inválido), `create(meta: dict) -> dict` (se já existir, devolve o existente), `get(id) -> dict|None`, `list() -> list[dict]`, `update(id, **fields) -> dict`, `delete(id)`, `read_timing(id) -> dict|None`, `write_timing(id, timing)`.

- [ ] Testes:
```python
def test_create_is_idempotent(tmp_path):
    lib = Library(tmp_path)
    lib.create({"id": "abcdefghijk", "title": "A"})
    assert lib.create({"id": "abcdefghijk", "title": "B"})["title"] == "A"
    assert len(lib.list()) == 1

@pytest.mark.parametrize("bad", ["..", "../etc/pass", "abc", "abcdefghij/"])
def test_rejects_bad_id(tmp_path, bad):
    with pytest.raises(ValueError):
        Library(tmp_path).dir(bad)
```
- [ ] Rodar `uv run pytest tests/test_library.py` (FAIL), implementar, rodar (PASS). JSON gravado em arquivo temporário + `os.replace`.
- [ ] Commit `feat: biblioteca em disco`.

### Task 3: YouTube

**Files:** Create `karaoke/youtube.py`, `tests/test_youtube.py`.

**Produces:** `search(query: str) -> list[{"id","title","channel","duration"}]` (`ytsearch5:` com `extract_flat`; ignora resultado sem duração), `download(id: str, dest: Path) -> Path` (melhor áudio, `noplaylist`, grava `source.<ext>`).

- [ ] Teste com `YoutubeDL.extract_info` substituído (sem rede): `search("x")` devolve só as 4 chaves e descarta a entrada com `duration=None`.
- [ ] FAIL, implementar, PASS. Commit `feat: busca e download`.

### Task 4: Letra e capa

**Files:** Create `karaoke/lyrics.py`, `tests/test_lyrics.py`.

**Produces:**
- `clean_title(title: str) -> str`
- `parse_lrc(lrc: str) -> list[Line]` (`words=[]`; `end` = próxima marca; última = start+5; marca sem texto só encerra a anterior)
- `search_lyrics(query: str) -> list[{"synced","plain","name","duration"}]` (`GET https://lrclib.net/api/search?q=`; descarta instrumentais)
- `pick(candidates, duration: float) -> dict|None` (só com `synced`, `|Δduração| <= 3`, o mais próximo)
- `find_art(query: str) -> str|None` (`https://itunes.apple.com/search?entity=song&limit=1&term=`; troca `100x100` por `600x600`)

- [ ] Testes:
```python
def test_clean_title():
    assert clean_title("Charlie Brown Jr. - Lugar ao Sol (Clipe Oficial) [HD]") == "Charlie Brown Jr. Lugar ao Sol"
    assert clean_title("Artist - Song ft. Someone (Official Video)") == "Artist Song"

def test_parse_lrc():
    lines = parse_lrc("[00:01.50]um\n[00:03.00]\n[00:10.00]dois")
    assert [(l["text"], l["start"], l["end"]) for l in lines] == [("um", 1.5, 3.0), ("dois", 10.0, 15.0)]

def test_pick_respects_duration():
    c = [{"synced": "x", "duration": 200}, {"synced": "y", "duration": 182}, {"synced": None, "duration": 180}]
    assert pick(c, 180)["synced"] == "y"
    assert pick(c, 100) is None
```
- [ ] FAIL, implementar, PASS. Commit `feat: letra e capa`.

### Task 5: Decisão da sincronia

**Files:** Create `karaoke/timing.py`, `tests/test_timing.py`.

**Consumes:** `parse_lrc`.
**Produces:** `choose(aligned: list[Line]|None, lrc: list[Line]|None, texts: list[str], voiced: list[tuple[float,float]]) -> Timing` e `spread(texts, voiced) -> list[Line]`.

Regras: alinhamento falha se `aligned` é `None`, se o número de linhas difere de `texts`, se a probabilidade média das palavras `< 0.4`, ou (com LRC) se a média de `|d - mediana(d)| > 2.0`, onde `d = aligned.start - lrc.start`. Sucesso → `palavra`; falha com LRC → `linha`; falha sem LRC → `espalhada` (tempo proporcional ao número de caracteres, só dentro de `voiced`). `offset` começa em `0.0`.

- [ ] Testes:
```python
def line(text, start, p=0.9):
    return {"text": text, "start": start, "end": start + 1,
            "words": [{"text": text, "start": start, "end": start + 1, "probability": p}]}

LRC = [line("a", 10), line("b", 20), line("c", 30)]
T = ["a", "b", "c"]

def test_constant_intro_offset_is_fine():
    got = choose([line("a", 25), line("b", 35), line("c", 45)], LRC, T, [])
    assert got["source"] == "palavra" and got["lines"][0]["start"] == 25

def test_drift_falls_back_to_lrc():
    assert choose([line("a", 10), line("b", 29), line("c", 30)], LRC, T, [])["source"] == "linha"

def test_low_confidence_pasted_is_spread_inside_voiced():
    got = choose([line(x, 0, 0.1) for x in T], None, T, [(5.0, 8.0), (20.0, 23.0)])
    assert got["source"] == "espalhada"
    assert [l["start"] for l in got["lines"]] == [5.0, 7.0, 21.0]

def test_no_voice_detected_still_returns_all_lines():
    assert len(choose(None, None, T, [])["lines"]) == 3
```
(Sem `voiced`: uma linha a cada 4 s.)
- [ ] FAIL, implementar, PASS. Commit `feat: escolha da sincronia`.

### Task 6: Subprocessos da GPU

**Files:** Create `karaoke/gpu/__init__.py`, `karaoke/gpu/separate.py`, `karaoke/gpu/align.py`.

**Produces:**
- `python -m karaoke.gpu.separate <pasta>`: `source.*` → `instrumental.flac` + voz (modelo BS-Roformer); voz → `lead.flac` + `backing.flac` (modelo karaokê). Trabalha em `<pasta>/tmp/` e só move os três quando todos existem. `Separator(output_dir=..., output_format="FLAC", model_file_dir="models")`; nomes via `separate(path, output_names)`.
- `python -m karaoke.gpu.align <pasta> <idioma>`: lê as linhas de texto em `<pasta>/lines.txt`; grava `<pasta>/align.json` = `{"lines": [Line]|null, "voiced": [[ini, fim]]}`. `model.align(lead, texto, language=idioma, original_split=True)`; `voiced` por energia RMS do `lead.flac` (limiar relativo, funde buracos < 0.5 s).

- [ ] Verificação real com uma música curta em `data/songs/teste/`: rodar `separate` e depois `align`.
  Expected: três `.flac`; ouvindo, o instrumental não tem voz principal; `align.json` com tantas linhas quanto `lines.txt`; `nvidia-smi` sem processo preso depois.
- [ ] Commit `feat: separação e alinhamento`.

### Task 7: Fila de preparo

**Files:** Create `karaoke/jobs.py`, `tests/test_jobs.py`.

**Consumes:** Tasks 2 a 6.
**Produces:** `Jobs(library, run=subprocess.run)` com `add(id)`, `process(id)` (síncrono), `start()` (thread única; reenfileira músicas fora de `pronta`/`sem_letra`/`erro`), `busy(id) -> bool`.

`process`: baixa se não há `source.*`; separa se falta algum `.flac`; se `meta.lyrics` é `None`, usa `pick(search_lyrics(clean_title(title)), duration)`; sem letra → `sem_letra`; senão alinha, `choose`, grava timing → `pronta`. Capa é opcional. Qualquer exceção → `erro` com a última linha do stderr.

- [ ] Testes (com `run`, `youtube.download` e `lyrics.*` falsos):
```python
def test_lyrics_site_down_leaves_sem_letra(...):      # search_lyrics levanta httpx.ConnectError
    assert lib.get(ID)["state"] == "sem_letra"
def test_art_failure_is_not_fatal(...):               # find_art levanta; state == "pronta", art is None
def test_gpu_failure_sets_erro(...):                  # run levanta CalledProcessError(stderr="CUDA out of memory")
    assert "CUDA out of memory" in lib.get(ID)["error"]
def test_start_requeues_interrupted(...):             # meta em "separando" volta para a fila; "pronta" não
def test_partial_separation_runs_again(...):          # só instrumental.flac existe: separate é chamado
```
- [ ] FAIL, implementar, PASS. Commit `feat: fila de preparo`.

### Task 8: API

**Files:** Create `karaoke/app.py`, `karaoke/__main__.py`, `tests/test_api.py`.

**Produces:** `create_app(library, jobs) -> FastAPI`.

| Rota | Faz |
|---|---|
| `GET /api/search?q=` | resultados do YouTube |
| `GET /api/songs` | lista de Meta |
| `POST /api/songs` `{id,title,channel,duration,language}` | cria e enfileira; `422` se `duration > 900` |
| `DELETE /api/songs/{id}` | `409` se em processamento |
| `POST /api/songs/{id}/retry` | reenfileira |
| `GET /api/songs/{id}/lyrics?q=` | candidatos do LRCLIB |
| `PUT /api/songs/{id}/lyrics` `{synced,plain,name,language}` | grava e realinha |
| `GET` e `PUT /api/songs/{id}/timing` | lê e salva ajustes (valida o formato Timing) |
| `GET /api/songs/{id}/audio/{instrumental\|lead\|backing}` | arquivo |
| `/` | `web/` estático |

Segurança local: `TrustedHostMiddleware` com `127.0.0.1` e `localhost`; método diferente de GET com `Origin` de outro host → `403`.

- [ ] Testes com `TestClient(base_url="http://127.0.0.1:8000")`: adicionar duas vezes → 1 música e 1 `jobs.add`; `duration=901` → 422; id `..` → 4xx; `Origin: http://evil.example` em POST → 403; `Host: evil.example` → 400.
- [ ] FAIL, implementar, PASS. `__main__` sobe uvicorn e `jobs.start()`. Commit `feat: API`.

### Task 9: Tocador e sincronia no navegador

**Files:** Create `web/sync.js`, `web/player.js`, `tests/sync.test.mjs`, `web/package.json` (`{"type":"module"}`).

**Produces:**
- `sync.js`: `activeAt(timing, t) -> {line: int, word: int}` (`-1` se nada; aplica `offset`), `shiftFrom(lines, i, newStart) -> lines` (move a linha `i` e todas as seguintes, com suas palavras; encurta o fim da anterior se sobrepor).
- `player.js`: `createPlayer(id) -> Promise<{play(), pause(), seek(s), position(), setVolume(track, v), duration, close()}>`. Volumes iniciais: instrumental 1, backing 1, lead 0. `position()` desconta `ctx.outputLatency`.

- [ ] Testes em `tests/sync.test.mjs` (`node:test`): com `offset: 2`, linha que começa em 10 fica ativa em `t=12` e não em `t=11`; `shiftFrom` na linha 1 em +3 s não altera a linha 0 e move palavras das linhas 1 e 2; `shiftFrom` na linha 0 move tudo.
- [ ] Run: `node --test tests/sync.test.mjs` — FAIL, implementar, PASS. Commit `feat: tocador e sincronia`.

### Task 10: Telas e teste de ponta a ponta

**Files:** Create `web/index.html`, `web/style.css`, `web/app.js`, `README.md` (como rodar).

Visual provisório (o design é outra etapa), usável por teclado.

- [ ] Biblioteca: busca com 5 resultados, prévia de 5 s (`youtube-nocookie.com/embed/<id>?start=<meio>&end=<meio+5>&autoplay=1`), escolha de idioma, "Adicionar"; lista com estado (atualiza a cada 2 s), erro com "Tentar de novo", apagar com confirmação.
- [ ] Letra: "Trocar letra" com busca no LRCLIB ou colar texto.
- [ ] Cantar: capa ao fundo; linha atual e a próxima, palavra destacada (na origem `linha`/`espalhada`, destaca a linha); play/pausa (espaço), barra de posição, três volumes; ajuste `-0,5 s`/`+0,5 s`; modo "marcar" em que clicar numa linha chama `shiftFrom(lines, i, posição - offset)`; aviso da origem dos tempos; ajustes salvos; tela cheia.
- [ ] Run: `uv run python -m karaoke`, abrir `http://127.0.0.1:8000`. Com uma música em português e uma em inglês: buscar, adicionar, esperar, cantar; conferir de ouvido o destaque; ajustar, recarregar e ver o ajuste mantido.
- [ ] `uv run pytest && node --test tests/sync.test.mjs` — tudo PASS. Commit `feat: interface da etapa 1`.
