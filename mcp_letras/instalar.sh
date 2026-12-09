#!/usr/bin/env bash
# Instala o MCP de letras no Umbrel (host), como serviço systemd. Rode com sudo, de dentro do clone:
#   sudo bash mcp_letras/instalar.sh
# O token novo é gerado aqui, em /etc/karaoke-mcp/env (0600, só root). Nunca é impresso.
set -euo pipefail

SONGS="${SONGS:-/data/umbrel-os/home/umbrel/umbrel/app-data/portainer/data/docker/data/volumes/karaoke_dados/_data/songs}"
PORT="${PORT:-8765}"
DEST=/opt/karaoke-mcp
ENVF=/etc/karaoke-mcp/env
HERE="$(cd "$(dirname "$0")" && pwd)"

[ "$(id -u)" = 0 ] || { echo "rode com sudo"; exit 1; }
# IP do tailnet: variável BIND, ou comando tailscale, ou interface tailscale0 (Tailscale como app do Umbrel)
BIND="${BIND:-}"
HAS_TS=0; command -v tailscale >/dev/null && HAS_TS=1
[ -z "$BIND" ] && [ "$HAS_TS" = 1 ] && BIND="$(tailscale ip -4 | head -1)"
[ -z "$BIND" ] && BIND="$(ip -4 -o addr show tailscale0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)"
[ -n "$BIND" ] || { echo "Não achei o IP do Tailscale. Rode de novo informando o IP 100.x do Umbrel:"; echo "  sudo BIND=100.x.y.z bash mcp_letras/instalar.sh"; exit 1; }
case "$BIND" in 100.*) ;; *) echo "IP $BIND não é do tailnet"; exit 1;; esac
[ -d "$SONGS" ] && ls "$SONGS" | grep -qE '^[A-Za-z0-9_-]{11}$' || { echo "pasta sem músicas: $SONGS"; exit 1; }

NAME=""; [ "$HAS_TS" = 1 ] && NAME="$(tailscale status --self --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"

install -d -m 755 "$DEST"
rm -rf "$DEST/mcp_letras" && cp -r "$HERE" "$DEST/mcp_letras" && rm -f "$DEST/mcp_letras/instalar.sh"
rm -rf "$DEST/venv"
python3 -m venv "$DEST/venv" || { rm -rf "$DEST/venv"; echo "Falta o pacote de ambientes Python. Rode: sudo apt install -y python3-venv   e depois rode este script de novo."; exit 1; }
"$DEST/venv/bin/pip" install -q -r "$DEST/mcp_letras/requirements.txt"

# Quem escreve na pasta: o usuário umbrel, se ele conseguir; senão root.
RUNAS=root
FIRST="$(ls "$SONGS" | grep -E '^[A-Za-z0-9_-]{11}$' | head -1)"
if sudo -u umbrel test -w "$SONGS/$FIRST/meta.json" 2>/dev/null; then RUNAS=umbrel; fi

install -d -m 700 /etc/karaoke-mcp
if [ ! -f "$ENVF" ]; then
  umask 077
  { echo "KARAOKE_MCP_TOKEN=$(head -c 48 /dev/urandom | base64 | tr -d '=+/\n')"; } > "$ENVF"
fi
# atualiza só as linhas que não são segredo
grep -v -E '^(KARAOKE_MCP_(SONGS|BIND|PORT|HOSTS))=' "$ENVF" > "$ENVF.new" || true
{ echo "KARAOKE_MCP_SONGS=$SONGS"; echo "KARAOKE_MCP_BIND=$BIND"; echo "KARAOKE_MCP_PORT=$PORT"
  [ -n "$NAME" ] && echo "KARAOKE_MCP_HOSTS=$NAME"; } >> "$ENVF.new"
chmod 600 "$ENVF.new" && mv "$ENVF.new" "$ENVF"

sed -e "s|@RUNAS@|$RUNAS|" -e "s|@SONGS@|$SONGS|" "$HERE/karaoke-mcp.service" > /etc/systemd/system/karaoke-mcp.service
systemctl daemon-reload
systemctl enable karaoke-mcp
systemctl restart karaoke-mcp
sleep 2
systemctl is-active karaoke-mcp
echo "MCP: http://$BIND:$PORT/mcp   (nome: http://${NAME:-?}:$PORT/mcp)"
echo "Token: sudo cat $ENVF   (linha KARAOKE_MCP_TOKEN; copie só o valor, direto para o Muse)"
