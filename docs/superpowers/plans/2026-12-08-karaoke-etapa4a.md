# Etapa 4A: ponte e computador — Plano

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** o karaokê de hoje funcionando em dois processos no notebook: a ponte (guarda e entrega) e o computador (processa e mostra).

**Architecture:** a ponte é o app atual com chave no lugar do loopback e um despachante de trabalhos no lugar do `Jobs`. O computador espelha a música numa pasta local, roda o `Jobs.process` de sempre e envia o resultado; um repasse local serve as páginas em `localhost`.

**Tech Stack:** Python 3.12, FastAPI, httpx (já instalados). Nenhuma dependência nova.

**Spec:** `docs/superpowers/specs/2026-12-08-karaoke-casa-design.md` (etapa 4A)

## Global Constraints

- `uv run python -m karaoke` (sem opções) e `--rede` continuam iguais; o modo dividido é opcional.
- A ponte nunca importa `karaoke.gpu` nem chama o computador.
- Na ponte, só a chave (`Authorization: Bearer`) faz anfitrião; loopback e `X-Forwarded-For` não contam.
- Convidado segue negado por padrão, com os limites atuais por IP; `/api/computador/*` é só da chave.
- O repasse do computador escuta só em 127.0.0.1 e recusa origem estranha; a chave nunca chega ao navegador.
- Chave: `KARAOKE_CHAVE` ou arquivo `<dados>/chave` (criado pela ponte, modo 0600, fora do git).
- Arquivos que sobem: `instrumental.flac`, `lead.flac`, `backing.flac`, `melody.json`, `timing.json`. Nada além.
- Textos para o usuário em português.

## Review Focus

- Computador desligado no meio do envio: ao voltar, completa sem a música aparecer pela metade.
- Ponte reiniciada com trabalho em andamento: a música volta à fila e não fica presa em "separando".
- Música apagada ou letra trocada enquanto o computador processa: resultado velho não ressuscita nem sobrescreve.
- Nome de arquivo ou id vindo do computador com `..`: recusado.
- Ponte fora do ar: o computador tenta de novo calado; o navegador mostra "Sem conexão com o karaokê".

---

> Mudança aprovada na execução (pedido do usuário): em vez de `day_code`, o QR vem de um
> `Invite` que o anfitrião liga e desliga e que vence em 6 h (`GET/POST/DELETE /api/room`).

### Task 1: Chave no lugar do loopback

**Files:** Modify `karaoke/guest.py`, `karaoke/app.py`; Test `tests/test_guest.py`

**Interfaces:**
- Produces: `create_app(library, jobs, queue, lan=None, key: str | None = None)`; `is_host(request, key) -> bool`; `day_code(key: str, day: date) -> str` (HMAC-SHA256 urlsafe, 22 chars).
- Com `key`: `lan = {"ip": ..., "port": ...}` sem `code`; o código do QR e do cookie é `day_code(key, date.today())`.

- [ ] Teste `test_with_a_key_loopback_alone_is_not_the_host`: cliente 127.0.0.1 sem cabeçalho → `GET /api/songs` 403; com `Authorization: Bearer <key>` → 200; de 192.168.3.50 com a chave → 200; chave errada → 403.
- [ ] Teste `test_guest_code_changes_every_day`: `day_code(k, d) != day_code(k, d + 1 dia)`; `/entrar?c=<código de ontem>` → 403; o de hoje → 303.
- [ ] Rodar: `uv run pytest -q tests/test_guest.py` → falha. Implementar com `hmac.compare_digest`. Rodar → passa, suíte inteira passa.
- [ ] Commit `feat: na ponte, quem manda é a chave`

### Task 2: Despachante de trabalhos

**Files:** Create `karaoke/bridge.py`; Modify `karaoke/app.py`; Test `tests/test_bridge.py`

**Interfaces:**
- `Dispatch(library, lease: float = 600, clock=time.monotonic)` com o mesmo contrato do `Jobs` que o app usa (`add`, `busy`, `pending`, `start`) mais:
  - `claim() -> str | None` (o mais antigo sem dono ou com prazo vencido),
  - `beat(id, state: str) -> bool` (renova; grava o estado só se a música não estava pronta),
  - `finish(id, fields: {"state","error","lyrics","art"}) -> bool` (move `staging/<id>/*` para a música, grava o meta por último; False se ninguém tinha o trabalho ou a música sumiu).
- `busy(id)` é True só enquanto o trabalho está reservado com prazo válido; música esperando pode ser apagada.
- `add_worker_routes(app, library, dispatch)`:
  - `POST /api/computador/pegar` → 204 ou `{"meta": ..., "files": {nome: sha256}}` (arquivos que a ponte tem, entre os cinco)
  - `POST /api/computador/{id}/vivo` `{"state"}` → 200/410
  - `GET /api/computador/{id}/arquivo/{nome}`; `PUT` idem grava em `staging/<id>/` (tmp + replace, máx. 200 MB); `HEAD` devolve `X-Sha256` do que está em staging
  - `POST /api/computador/{id}/pronto` → 200/410

- [ ] Testes: `claim` entrega uma vez; após o prazo (relógio falso) entrega de novo; `start()` recoloca música em "separando"; `finish` sem reserva → False e nada muda; música apagada → False e staging limpo; antes do `finish` a música não tem os FLACs nem está "pronta"; depois tem os dois; `PUT .../arquivo/..%2Fmeta.json` e `.../arquivo/meta.json` → 404/422; convidado recebe 403 nas rotas.
- [ ] Rodar → falha; implementar; rodar → passa.
- [ ] Commit `feat: despachante de trabalhos na ponte`

### Task 3: O computador processa para a ponte

**Files:** Create `karaoke/worker.py`; Modify `karaoke/jobs.py`; Test `tests/test_worker.py`, `tests/test_jobs.py`

**Interfaces:**
- Consumes: rotas da Task 2.
- `work_once(client: httpx.Client, library: Library, jobs: Jobs) -> bool` (False sem trabalho). `client` já leva `base_url` e o cabeçalho da chave.
- `run(client, library, jobs, idle: float = 10)`: laço; erro de rede espera e tenta de novo.
- Espelho: `meta.json` e `timing.json` locais passam a ser os da ponte (timing local é apagado se a ponte não tem); áudio e melodia só são baixados se faltarem. Uma thread manda `vivo` a cada 30 s com o estado local. Antes de enviar cada arquivo, `HEAD` e pula se o sha256 bate.
- `Jobs.process` passa a baixar do YouTube só quando faltam as três faixas **e** o `source.*`.

- [ ] Testes (cliente = `TestClient` da ponte, GPU falsa): uma música pedida vira "pronta" na ponte com os cinco arquivos; envio que falha no terceiro arquivo e roda de novo não reenvia os dois primeiros; letra trocada na ponte (timing apagado) é realinhada sem baixar do YouTube (download falso que levanta erro); erro de GPU chega à ponte como "erro" com a mensagem.
- [ ] Rodar → falha; implementar; rodar → passa.
- [ ] Commit `feat: computador prepara músicas para a ponte`

### Task 4: Repasse local

**Files:** Create `karaoke/proxy.py`; Test `tests/test_proxy.py`

**Interfaces:**
- `create_proxy(bridge_url: str, key: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI`: serve `web/` e repassa `/api/{path}` (método, query, corpo, `Content-Type`, `Range`) com a chave, em streaming, devolvendo status e `Content-Type`/`Content-Length`/`Content-Range`. `TrustedHost` 127.0.0.1/localhost e a mesma checagem de `Origin` do app. Ponte fora do ar → 502 `{"detail": "Sem conexão com o karaokê."}`.
- `/api/computador/*` não é repassado (404).

- [ ] Testes com `httpx.MockTransport`: a chave vai para a ponte e não volta na resposta; `Origin: http://evil.example` em POST → 403 sem chamar a ponte; `Host: evil.example` → 400; ponte fora → 502; `/api/computador/pegar` → 404; `GET /app.js` é servido localmente.
- [ ] Rodar → falha; implementar; rodar → passa.
- [ ] Commit `feat: repasse local com a chave`

### Task 5: Ligar tudo no notebook

**Files:** Modify `karaoke/__main__.py`, `README.md`, `web/app.js` (rótulo)

**Interfaces:**
- `python -m karaoke --ponte [--endereco IP] [--porta 8000] [--dados PASTA]`: `create_app` com `Dispatch`, escuta em 0.0.0.0, cria a chave se faltar.
- `python -m karaoke --computador URL [--dados PASTA]`: thread do `worker.run` + `create_proxy` em 127.0.0.1:8000. Pasta de espelho padrão: `data-computador/` (no `.gitignore`).
- Estado "fila" na lista do PC com ponte: "Esperando o computador".

- [ ] Subir a ponte na porta 8100 com uma cópia de `data/` em `/tmp` de rascunho e o computador na 8000.
- [ ] Verificar no navegador: lista de músicas aparece; uma música toca pelo repasse; pedir uma música nova → o computador prepara → vira "Pronta"; matar o computador no meio e religar completa a música.
- [ ] `uv run pytest -q` e `node --test tests/*.test.mjs` passam. README com os dois comandos. Commit `feat: modos ponte e computador`
