#!/bin/sh
# Liga o karaokê e abre a tela. Fechar o terminal desliga.
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
PATH="$HOME/.local/bin:$PATH"
port=${KARAOKE_PORTA:-8000}
url="http://localhost:$port"

curl -s -o /dev/null "$url" && exec xdg-open "$url" # já está ligado
(i=0; while [ $i -lt 60 ]; do curl -s -o /dev/null "$url" && exec xdg-open "$url"; i=$((i + 1)); sleep 1; done) &

# data-computador/ponte aparece depois que as músicas vão para o Umbrel
if [ -s data-computador/ponte ]; then
    # KARAOKE_SO_TELA=1 quando é o servidor que prepara as músicas
    uv run python -m karaoke --computador "$(cat data-computador/ponte)" --porta "$port" ${KARAOKE_SO_TELA:+--sem-preparo}
else
    uv run python -m karaoke --rede --porta "$port"
fi
echo "O karaokê parou. Aperte Enter para fechar."
read -r _
