"""Gera dist/pilha.yml: um arquivo só, com o código da ponte e a chave, para o Portainer.

Uso: uv run python ponte/pacote.py IP-DO-SERVIDOR [--internet]
--internet: abre só o /mcp (correção de letras) num endereço https://karaoke.<sua rede>.ts.net, pelo Tailscale Funnel.
"""

import base64
import io
import os
import secrets
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = 8420
CHUNK = 4_000  # o Kate quebra linhas acima de 10 mil letras, e o arquivo colado vem estragado

# Só a ponte: guarda e entrega. Nada de torch nem GPU (isso fica no notebook).
DOCKERFILE = """FROM python:3.12-slim AS build
WORKDIR /app
{payload}
RUN base64 -d p.b64 | tar xz
RUN pip install --no-cache-dir --no-compile --target /deps -r ponte/requirements.txt

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /deps /deps
COPY --from=build /app/karaoke karaoke
COPY --from=build /app/web web
RUN useradd -u 1000 -m karaoke && mkdir /dados && chown karaoke /dados
USER karaoke
VOLUME /dados
ENV PYTHONPATH=/deps PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1"""


# Aparelho próprio no Tailscale. Sem chave aqui: na primeira vez, o registro (logs) dele mostra um link para aprovar.
# Só /mcp existe nesse endereço; as telas e as músicas não.
# Sem "hostname: karaoke": o contêiner acharia a si mesmo no lugar do serviço karaoke.
INTERNET = """  internet:
    image: tailscale/tailscale:v1.106.6
    restart: unless-stopped
    environment:
      TS_HOSTNAME: karaoke
      TS_STATE_DIR: /var/lib/tailscale
      TS_SERVE_CONFIG: /config/serve.json
      TS_USERSPACE: "true"
      TS_BOOT_TIMEOUT: 15m  # o padrão, 1 min, troca o link antes de dar tempo de aprovar
    configs:
      - source: serve
        target: /config/serve.json
    volumes: ["tailscale:/var/lib/tailscale"]
    depends_on: [karaoke]
    mem_limit: 128m
configs:
  serve:
    content: |
      {"TCP": {"443": {"HTTPS": true}},
       "Web": {"$${TS_CERT_DOMAIN}:443": {"Handlers": {"/mcp": {"Proxy": "http://karaoke:%d/mcp"}}}},
       "AllowFunnel": {"$${TS_CERT_DOMAIN}:443": true}}
""" % PORT


def make(root: Path, ip: str, internet: bool = False) -> Path:
    key_file = root / "data-computador" / "chave"
    if not key_file.exists():
        key_file.parent.mkdir(parents=True, exist_ok=True)
        _secret(key_file, secrets.token_urlsafe(32))
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name in ("ponte/requirements.txt", "karaoke", "web"):
            tar.add(root / name, name, filter=lambda i: None if "__pycache__" in i.name else i)
    code = base64.b64encode(packed.getvalue()).decode()
    payload = "\n".join(f"RUN echo {code[i:i + CHUNK]} >> p.b64" for i in range(0, len(code), CHUNK))
    dockerfile = "".join(f"        {line}\n" for line in DOCKERFILE.format(payload=payload).splitlines())
    path = root / "dist" / "pilha.yml"
    path.parent.mkdir(exist_ok=True)
    _secret(path, f"""# Portainer: Stacks > Add stack > Upload. Tem a chave da casa: não compartilhe.
services:
  karaoke:
    image: karaoke-ponte:latest
    pull_policy: build
    build:
      context: .
      dockerfile_inline: |
{dockerfile}    restart: unless-stopped
    command: ["python", "-m", "karaoke", "--ponte", "--dados", "/dados", "--porta", "{PORT}", "--endereco", "{ip}"]
    environment:
      KARAOKE_CHAVE: "{key_file.read_text().strip()}"
    ports: ["{PORT}:{PORT}"]
    volumes: ["dados:/dados"]
    mem_limit: 300m
{INTERNET if internet else ""}volumes:
  dados: {{}}
{"  tailscale: {}" if internet else ""}
""")
    return path


def _secret(path: Path, text: str):
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
        file.write(text)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--internet"]
    if len(args) != 1:
        sys.exit("uso: uv run python ponte/pacote.py IP-DO-SERVIDOR [--internet]")
    print(make(ROOT, args[0], "--internet" in sys.argv))
