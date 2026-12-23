#!/bin/sh
# Atualiza o app num Fire Stick que já tem o karaokê, sem abrir nada na TV nem mexer no link gravado.
# Espera o stick ligar e o karaokê sair da frente. Uso: fire/atualizar.sh 192.168.3.50 [MINUTOS]
set -eu
cd "$(dirname "$0")/.."
STICK="$1:5555"
APP=casa.karaoke.tv
LIMIT=$(($(date +%s) + ${2:-1} * 60))
NEW=$(sed -n 's/.*versionName="\([^"]*\)".*/\1/p' fire/AndroidManifest.xml)
WHY="o stick não respondeu"
while :; do
  timeout 10 adb connect "$STICK" >/dev/null 2>&1 || true
  case "$(timeout 10 adb -s "$STICK" get-state 2>&1 || true)" in
    device)
      OLD=$(timeout 10 adb -s "$STICK" shell dumpsys package $APP | sed -n 's/.*versionName=//p' | head -1 | tr -d '\r')
      [ "$OLD" = "$NEW" ] && { echo "Pronto: versão $NEW instalada."; exit 0; }
      [ -n "$OLD" ] || { echo "Este stick não tem o karaokê: use fire/instalar.sh"; exit 1; }
      if timeout 10 adb -s "$STICK" shell dumpsys window | grep mCurrentFocus | grep -q $APP; then WHY="alguém está usando o karaokê"
      else timeout 120 adb -s "$STICK" install -r dist/karaoke-tv.apk && continue; WHY="a instalação falhou"; fi ;;
    *unauthorized*) WHY="falta aceitar o aviso de depuração na TV" ;;
  esac
  [ "$(date +%s)" -lt "$LIMIT" ] || { echo "Não deu: $WHY."; exit 1; }
  sleep 30
done
