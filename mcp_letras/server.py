"""Servidor MCP só de letras do karaokê. Streamable HTTP em /mcp, só pela rede Tailscale.

Variáveis de ambiente (nenhuma é versionada):
  KARAOKE_MCP_SONGS   pasta das músicas (obrigatória)
  KARAOKE_MCP_TOKEN   token Bearer, 32+ caracteres (obrigatória)
  KARAOKE_MCP_BIND    IP do tailnet (100.64.0.0/10) ou 127.0.0.1 (obrigatória)
  KARAOKE_MCP_PORT    porta, padrão 8765
  KARAOKE_MCP_HOSTS   nomes extras aceitos no Host, separados por vírgula (ex.: nome MagicDNS do tailnet)
"""
import hmac
import ipaddress
import os
import sys
from pathlib import Path

import uvicorn
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .store import Store, StoreError

TAILNET = ipaddress.ip_network("100.64.0.0/10")


def check_bind(host: str) -> str:
    ip = ipaddress.ip_address(host)
    if not (ip in TAILNET or ip == ipaddress.ip_address("127.0.0.1")):
        raise SystemExit(f"recusado: {host} não é um IP do Tailscale (100.64.0.0/10) nem 127.0.0.1")
    return host


def build_mcp(store: Store) -> MCPServer:
    mcp = MCPServer("karaoke-letras")

    @mcp.tool()
    def list_songs() -> list:
        """Lista as músicas do karaokê: id, título, idioma, estado e se têm letra."""
        return store.list_songs()

    @mcp.tool()
    def read_lyrics(song_id: str) -> dict:
        """Lê a letra de uma música pelo id (11 caracteres): texto simples, letra com tempo e linhas da tela."""
        try:
            return store.read_lyrics(song_id)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def update_lyrics(song_id: str, plain: str, synced: str | None = None) -> dict:
        """Salva a letra corrigida de uma música. Faz backup .bak antes; não altera a sincronia."""
        try:
            return store.update_lyrics(song_id, plain, synced)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def read_timing(song_id: str) -> dict:
        """Lê o timing.json da música: linhas e palavras com texto, início e fim. Só leitura."""
        try:
            return store.read_timing(song_id)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def update_timing_text(song_id: str, replacements: list[dict], dry_run: bool = False) -> dict:
        """Troca só o texto no timing.json. replacements: [{"old": texto exato, "new": texto novo}].
        Não muda start, end nem probability, faz backup .bak antes e avisa o que não achou."""
        try:
            return store.update_timing_text(song_id, replacements, dry_run)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def add_timing_line(song_id: str, text: str, start: float, end: float,
                        after_index: int | None = None, dry_run: bool = False) -> dict:
        """Insere uma linha nova no timing.json (palavras divididas entre start e end, em segundos).
        after_index opcional: insere depois dessa linha; sem ele, insere na ordem do tempo. Não muda as outras linhas."""
        try:
            return store.add_timing_line(song_id, text, start, end, after_index, dry_run)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def delete_timing_line(song_id: str, line_index: int | None = None, old_text: str | None = None,
                           dry_run: bool = False) -> dict:
        """Remove UMA linha de letra do timing.json, por line_index ou pelo texto exato (old_text). Não apaga arquivos."""
        try:
            return store.delete_timing_line(song_id, line_index, old_text, dry_run)
        except StoreError as error:
            raise ValueError(str(error))

    @mcp.tool()
    def set_line_singer(song_id: str, assignments: list[dict], dry_run: bool = False) -> dict:
        """Define quem canta cada linha (cor da letra) no timing.json, mudando SÓ o campo 'singers'.

        assignments: lista de {"line_index": N, "singer": X} ou {"from_index": A, "to_index": B, "singer": X}
        (índices de read_timing; from/to inclusivos). Valores de singer, os mesmos do app:
          0 = "cor 1" (azul #4da3ff sem capa), 1 = "cor 2" (vermelho #ff5c6c), 2 = "cor 3" (verde #4fdc84).
          Com capa, as 3 cores saem das cores principais dela. O app não tem masculino/feminino: é só o número.
          Lista = vários cantores na mesma linha, em degradê na ordem crescente, ex. [0, 1] = cor 1 e cor 2 juntas.
          null (ou []) = limpa a cor da linha. Itens inválidos são recusados e listados em 'rejected'; os válidos valem.
        Faz backup .bak e não muda texto, tempos nem palavras. dry_run=true só mostra o que mudaria."""
        try:
            return store.set_line_singer(song_id, assignments, dry_run)
        except StoreError as error:
            raise ValueError(str(error))

    return mcp


class BearerOnly:
    """Exige o token em toda chamada e só deixa passar /mcp."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return
        headers = dict(scope["headers"])
        given = headers.get(b"authorization", b"")
        ok = given[:7].lower() == b"bearer " and hmac.compare_digest(given[7:].strip(), self.token)
        if not ok:
            return await self._deny(send, 401)
        if scope["path"] != "/mcp":
            return await self._deny(send, 404)
        await self.app(scope, receive, send)

    @staticmethod
    async def _deny(send, status):
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"text/plain"), (b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})


def build_app(store: Store, token: str, hosts: list[str]):
    if len(token) < 32:
        raise SystemExit("token curto demais (mínimo 32 caracteres)")
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[h for host in hosts for h in (host, f"{host}:*")],
        allowed_origins=[],
    )
    inner = build_mcp(store).streamable_http_app(stateless_http=True, json_response=True, transport_security=security)
    return BearerOnly(inner, token)


def main():
    try:
        songs, token = os.environ["KARAOKE_MCP_SONGS"], os.environ["KARAOKE_MCP_TOKEN"]
        host = check_bind(os.environ["KARAOKE_MCP_BIND"])
    except KeyError as missing:
        raise SystemExit(f"falta a variável {missing}")
    port = int(os.environ.get("KARAOKE_MCP_PORT", "8765"))
    names = [n.strip() for n in os.environ.get("KARAOKE_MCP_HOSTS", "").split(",") if n.strip()]
    app = build_app(Store(Path(songs)), token, [host, *names])
    uvicorn.run(app, host=host, port=port, lifespan="on", access_log=False, server_header=False)


if __name__ == "__main__":
    sys.exit(main())
