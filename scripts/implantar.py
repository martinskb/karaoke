"""Atualiza a stack "karaoke" no Portainer do Umbrel. Uso: uv run python scripts/implantar.py [dist/pilha-HHMM.yml]

O token do Portainer fica em ~/.config/karaoke/portainer-token (My account > Access tokens).
"""
import sys
from pathlib import Path

import httpx

PORTAINER = "http://192.168.3.69:9000"
STACK = "karaoke"
token = (Path.home() / ".config/karaoke/portainer-token").read_text().strip()
new = Path(sys.argv[1]) if len(sys.argv) > 1 else max(Path("dist").glob("pilha-*.yml"), key=lambda p: p.stat().st_mtime)

api = httpx.Client(base_url=f"{PORTAINER}/api", headers={"X-API-Key": token}, timeout=900)
stack = next((s for s in api.get("/stacks").raise_for_status().json() if s["Name"] == STACK), None)
if not stack:
    sys.exit(f"não achei a stack {STACK}")

# cópia do que está no ar, para voltar atrás se precisar (tem a chave da casa: só o dono lê)
before = api.get(f"/stacks/{stack['Id']}/file").raise_for_status().json()["StackFileContent"]
backup = Path("dist/pilha-no-ar.yml")
backup.touch(mode=0o600)
backup.write_text(before)

content = new.read_text()
if content == before:
    sys.exit(f"{new} já é o que está no ar")
api.put(f"/stacks/{stack['Id']}", params={"endpointId": stack["EndpointId"]},
        json={"stackFileContent": content, "env": stack.get("Env") or [], "prune": False, "pullImage": False}
        ).raise_for_status()
print(f"{STACK} atualizada com {new}; a anterior ficou em {backup}")
