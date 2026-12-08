"""Gera em dist/ o que se leva ao Portainer: o código da ponte e a pilha com a chave.

Uso: uv run python ponte/pacote.py [IP do Umbrel]
"""

import os
import secrets
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = 8420


def make(root: Path, ip: str) -> Path:
    key_file = root / "data-computador" / "chave"
    if not key_file.exists():
        key_file.parent.mkdir(parents=True, exist_ok=True)
        _secret(key_file, secrets.token_urlsafe(32))
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    with tarfile.open(dist / "karaoke-ponte.tar.gz", "w:gz") as tar:
        tar.add(root / "ponte" / "Dockerfile", "Dockerfile")
        for name in ("ponte/requirements.txt", "karaoke", "web"):
            tar.add(root / name, name, filter=lambda i: None if "__pycache__" in i.name else i)
    _secret(dist / "pilha.yml", f"""# Cole no Portainer (Stacks > Add stack). Tem a chave da casa: não compartilhe.
# Antes: Images > Build a new image > Upload, nome karaoke-ponte:latest (senão dá "No such image").
services:
  karaoke:
    image: karaoke-ponte:latest
    pull_policy: never
    restart: unless-stopped
    command: ["python", "-m", "karaoke", "--ponte", "--dados", "/dados", "--porta", "{PORT}", "--endereco", "{ip}"]
    environment:
      KARAOKE_CHAVE: "{key_file.read_text().strip()}"
    ports: ["{PORT}:{PORT}"]
    volumes: ["dados:/dados"]
    mem_limit: 300m
volumes:
  dados: {{}}
""")
    return dist


def _secret(path: Path, text: str):
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
        file.write(text)


if __name__ == "__main__":
    print(make(ROOT, sys.argv[1] if len(sys.argv) > 1 else "192.168.3.69"))
