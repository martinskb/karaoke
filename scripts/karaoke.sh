#!/bin/sh
# Liga o karaokê em segundo plano (sem terminal) e abre a tela. "karaoke.sh desligar" desliga.
self=$(readlink -f "$0")
cd "$(dirname "$self")/.." || exit 1
PATH="$HOME/.local/bin:$PATH"
port=${KARAOKE_PORTA:-8000}
url="http://localhost:$port"
aviso() {
    echo "$1"
    notify-send -a "Lá em casa" -i "$(dirname "$0")/../web/icone.svg" "Lá em casa" "$1" 2>/dev/null
}

abrir() { # janela própria, como um app, se o navegador padrão souber; senão, uma aba
    case $(xdg-settings get default-web-browser 2>/dev/null) in
    *brave* | *chrom*)
        for b in brave brave-browser chromium google-chrome-stable; do
            command -v "$b" >/dev/null && exec "$b" --app="$url"
        done ;;
    esac
    exec xdg-open "$url"
}

case "$1" in
desligar)
    systemctl --user stop karaoke 2>/dev/null && aviso "Desligado." || aviso "Já estava desligado."
    exit ;;
servir) # o que roda em segundo plano
    # data-computador/ponte aparece depois que as músicas vão para o servidor
    if [ -s data-computador/ponte ]; then
        # KARAOKE_SO_TELA=1 quando é o servidor que prepara as músicas
        exec uv run python -m karaoke --computador "$(cat data-computador/ponte)" --porta "$port" ${KARAOKE_SO_TELA:+--sem-preparo}
    fi
    exec uv run python -m karaoke --rede --porta "$port" ;;
esac

curl -s -o /dev/null "$url" && abrir # já está ligado
# OOMPolicy=continue: se faltar memória numa música, só ela falha; o karaokê continua aberto
systemd-run --user --quiet --collect --unit=karaoke -p OOMPolicy=continue --setenv=PATH="$PATH" --setenv=KARAOKE_PORTA="$port" \
    --setenv=KARAOKE_SO_TELA="$KARAOKE_SO_TELA" "$self" servir
i=0
while [ $i -lt 60 ]; do
    if curl -s -o /dev/null "$url"; then
        aviso "Ligado. Para desligar, clique com o botão direito no atalho."
        abrir
    fi
    systemctl --user is-active -q karaoke || break
    i=$((i + 1))
    sleep 1
done
aviso "Não ligou. Detalhes: journalctl --user -u karaoke"
exit 1
