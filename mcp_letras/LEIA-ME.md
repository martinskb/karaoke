# MCP de letras

Servidor MCP pequeno, só para letras. Streamable HTTP em `/mcp`, só na rede Tailscale, com token Bearer.

Ferramentas (só estas): `list_songs`, `read_lyrics`, `update_lyrics`, `read_timing`, `update_timing_text`, `add_timing_line`, `delete_timing_line`, `set_line_singer`.

- Só enxerga a pasta das músicas. IDs fora do formato de 11 caracteres, `..`, caminho absoluto e links simbólicos são recusados.
- `update_timing_text` troca só o texto (linha e palavras) no `timing.json`, com backup `.bak`. `start`, `end` e `probability` não mudam; se a troca muda a quantidade de palavras, o tempo total do trecho é mantido e dividido pelo tamanho das palavras novas. Texto antigo não encontrado é avisado e nada é inventado. `dry_run: true` mostra o que mudaria sem gravar.
- `add_timing_line` insere uma linha nova (palavras divididas entre `start` e `end`); `delete_timing_line` remove só UMA linha de letra (por índice ou texto exato). As duas fazem backup `.bak`, não mexem nas outras linhas, não apagam arquivos nem pedem realinhamento.
- `set_line_singer` muda só o campo `singers` de cada linha do `timing.json` (o mesmo do app: 0, 1 e 2 = cor 1, cor 2 e cor 3; lista = degradê; null limpa) e `read_timing` passa a mostrar esse campo.
- `update_lyrics` grava só o campo `lyrics` do `meta.json`, depois de copiar o original para `meta.json.AAAAMMDD-HHMMSS.bak`. Não toca em `timing.json`.
- Recusa subir em IP que não seja do Tailscale (100.64.0.0/10) ou 127.0.0.1.
- O token fica em `/etc/karaoke-mcp/env` (0600), gerado na instalação. Nada de segredo neste repositório.

Instalar no Umbrel: `sudo bash mcp_letras/instalar.sh`. Testar (só leitura):

```
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_songs","arguments":{}}}' \
  http://IP-DO-TAILNET:8765/mcp
```
