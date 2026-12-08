# Karaokê, etapa 3: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fila pelo celular na rede de casa, visual "Encarte" e auxílios que ligam e desligam.

**Architecture:** O mesmo servidor ganha um modo `--rede` com um porteiro que separa anfitrião (loopback) de convidado. A fila é um JSON em disco; telas atualizam por consulta a cada 2 s.

**Tech Stack:** o atual, mais `segno` (QR) e a fonte Bricolage Grotesque (OFL), baixada para `web/fonts/`.

**Spec:** `docs/superpowers/specs/2026-12-08-karaoke-design.md` (seção "Etapa 3")

## Global Constraints
- Sem `--rede`, o servidor ouve só em `127.0.0.1`.
- Anfitrião = `ipaddress.ip_address(client).is_loopback`; nunca olhar `X-Forwarded-For`; `uvicorn` com `proxy_headers=False`.
- `TrustedHost` recebe o IP da rede, nunca `*`; a checagem de `Origin` continua.
- Convidado: negado por padrão (inclui `/docs`, `/openapi.json`, áudio e arquivos fora da lista).
- Do convidado o servidor só aceita id de vídeo (`^[A-Za-z0-9_-]{11}$`) e nome (1 a 30 caracteres); título, canal e duração o servidor busca.
- Nenhuma resposta devolve token ou IP de outra pessoa. Texto de fora só por `textContent`.
- Limites: 3 pendentes por aparelho, 20 na fila, 10 buscas/min por IP, 900 s, 200 MB.

## Review Focus
1. Convidado tentando rota de anfitrião (apagar música, ver áudio, `/docs`) é recusado (Task 3).
2. Música da fila ainda preparando, com erro ou sem letra: o PC mostra o estado e não deixa começar (Task 6).
3. Música apagada que estava na fila some da fila (Task 3).
4. Duas pessoas pedem a mesma música: uma preparação, duas vezes na fila (Task 1 e 3).
5. Servidor reiniciado: fila mantida; celular com QR antigo recebe aviso para ler de novo (Task 3 e 4).

---

### Task 1: Fila
**Files:** Create `karaoke/queue.py`, `tests/test_queue.py`.
**Produces:** `Queue(path)` com `add(song_id, name, owner) -> item` (levanta `Full` acima de 3 por dono ou 20 no total; `owner=None` é o anfitrião, sem limite por dono), `remove(item_id, owner=None) -> bool` (convidado só o próprio), `drop_song(song_id)`, `view(owner) -> [{"item","song_id","name","mine"}]`. Escrita com lock e `os.replace`.
- [ ] Testes: 4º item do mesmo dono → `Full`; 21º → `Full`; remover de outro → `False`; mesma música duas vezes → 2 itens; `view` não contém o dono; reabrir o arquivo mantém a ordem.
- [ ] FAIL, implementar, PASS, commit.

### Task 2: Entrada do YouTube blindada
**Files:** Modify `karaoke/youtube.py`, `tests/test_youtube.py`.
**Produces:** `info(id) -> {"id","title","channel","duration"}`; `download` com `max_filesize=200 MB` e `match_filter` que recusa duração ausente ou > 900 s e ao vivo.
- [ ] Testes com `extract_info` falso: `info` devolve as 4 chaves; o filtro recusa `duration=901`, `None` e `is_live`.
- [ ] FAIL, implementar, PASS, commit.

### Task 3: Porteiro e API da fila
**Files:** Create `karaoke/guest.py`, `tests/test_guest.py`; Modify `karaoke/app.py`, `karaoke/__main__.py`, `pyproject.toml`.
**Produces:** `create_app(library, jobs, queue, lan=None)` com `lan = {"ip": str, "code": str}`.

| Rota | Quem |
|---|---|
| `GET /entrar?c=` → cookies `sessao` e `aparelho` (`HttpOnly`, `SameSite=Strict`), redireciona para `/celular.html` | convidado |
| `GET /celular.html`, `/celular.js`, `/celular.css`, `/fonts/*` | convidado |
| `GET /api/search`, `GET /api/queue`, `POST /api/queue {song_id,name}`, `DELETE /api/queue/{item}` | convidado e anfitrião |
| `GET /api/room` → `{"url", "qr_svg"}` ou `null` | anfitrião |
| todas as demais | anfitrião |

`GET /api/queue` junta título e estado da música. `DELETE /api/songs/{id}` chama `drop_song`. `--rede`: bind `0.0.0.0`, IP descoberto por socket UDP, `secrets.token_urlsafe(16)`, `secrets.compare_digest`, `Referrer-Policy: no-referrer`.
- [ ] Testes com `TestClient(app, client=("192.168.3.50", 1))`: sem cookie → 403; código errado → 403; com cookie, busca 200 e `DELETE /api/songs/x`, `/docs`, `/api/songs`, áudio → 403; 11ª busca no minuto → 429; `POST /api/queue` ignora título enviado e usa `youtube.info`; vídeo de 901 s → 422; `X-Forwarded-For: 127.0.0.1` continua convidado; apagar música tira da fila.
- [ ] FAIL, implementar, PASS, commit.

### Task 4: Página do celular
**Files:** Create `web/celular.html`, `web/celular.js`, `web/celular.css`.
Nome pedido uma vez (`localStorage`); busca; "Entrar na fila"; fila com "Tirar" só no que é `mine`; 403 vira "Leia o QR code de novo".
- [ ] Verificar no painel em tamanho de celular. Commit.

### Task 5: Ajustes
**Files:** Create `web/settings.js`, `tests/settings.test.mjs`; Modify `web/app.js`, `web/index.html`.
**Produces:** `KEYS = ["guia","ponteiro","nota","contagem","proxima","capa","volumes","sincronia","trecho"]`, `PRESETS = {cantar: {...}, treino: {...}}` (`cantar`: só `contagem`, `proxima`, `capa`; `treino`: tudo), `load(storage) -> settings` (padrão `treino`; JSON estragado volta ao padrão), `save(storage, settings)`.
- [ ] Testes de `load`/`save`/presets. FAIL, implementar, PASS. Cada chave esconde o elemento correspondente (`data-aid="<chave>"`). Commit.

### Task 6: Visual Encarte e fila no PC
**Files:** Modify `web/index.html`, `web/style.css`, `web/app.js`; Create `web/fonts/`.
- Tokens: uma matiz por música (da capa; padrão 270). Fundo `radial-gradient` de `hsl(h 60% 22%)` a `hsl(h 70% 5%)`; texto branco; destaque `--accent`. Uma família: Bricolage Grotesque.
- Cantar: título no alto à esquerda, "Ajustes" à direita; letra grande à esquerda; "A seguir: nome, música" e nota embaixo; controles somem após 3 s tocando e voltam ao mexer o mouse ou teclado (nunca somem com foco dentro deles).
- Início: busca grande, músicas com miniatura da capa, fila numerada com quem pediu, "Começar" (só se `pronta`), QR quando em `--rede`.
- Ao acabar a música da fila: sai da fila e mostra a próxima com "Começar".
- [ ] Verificar no painel (início, cantar, ajustes, celular). Teclado e `prefers-reduced-motion`. Commit.

### Task 7: Fechamento
- [ ] `uv run pytest && node --test tests/*.test.mjs`; revisão final; `README.md` com `--rede` e o comando do firewall:
  `sudo ufw allow from 192.168.3.0/24 to any port 8000 proto tcp` (o usuário roda).
- [ ] Teste com um celular de verdade (precisa do usuário).
