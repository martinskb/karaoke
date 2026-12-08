#!/bin/sh
# Instala o app num Fire Stick e grava nele o link da tela.
# Uso: fire/instalar.sh 192.168.3.50 sala
set -eu
cd "$(dirname "$0")/.."
[ $# -eq 2 ] || { echo "uso: fire/instalar.sh IP-DO-STICK NOME-DA-TELA"; exit 1; }
STICK="$1:5555"
APP=casa.karaoke.tv
LINK=$(uv run python -m karaoke --tv "$2")
[ -f dist/karaoke-tv.apk ] || fire/gerar.sh

adb connect "$STICK"
adb -s "$STICK" get-state >/dev/null 2>&1 || { echo "Aceite o aviso de depuração na TV e rode de novo."; exit 1; }
adb -s "$STICK" install -r dist/karaoke-tv.apk
adb -s "$STICK" shell pm clear "$APP" >/dev/null
adb -s "$STICK" shell "am start -n $APP/.Main --es url '$LINK'" >/dev/null
echo "Pronto: o Karaokê está aberto na TV \"$2\"."
