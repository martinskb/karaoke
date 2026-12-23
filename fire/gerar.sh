#!/bin/sh
# Gera dist/karaoke-tv.apk só com o kit do Android e o Java (sem Gradle).
set -eu
cd "$(dirname "$0")/.."
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk}"
PATH="$JAVA_HOME/bin:$PATH"
export JAVA_HOME PATH
TOOLS=$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)
JAR=$(ls -d "$SDK"/platforms/*/android.jar | sort -V | tail -1)
OUT=$(mktemp -d)
APK=dist/${PACOTE:-karaoke-tv}.apk # PACOTE=outro.nome gera uma cópia de teste que convive com o app
trap 'rm -rf "$OUT"' EXIT
# a chave de assinatura fica fora do git: sem a mesma, atualizar o app exige desinstalar
KEYS=data-computador/fire.keystore
mkdir -p dist data-computador
[ -f "$KEYS" ] || keytool -genkeypair -keystore "$KEYS" -storepass karaoke -keypass karaoke -alias tv \
  -keyalg RSA -keysize 2048 -validity 10000 -dname CN=karaoke

"$TOOLS/aapt2" compile --dir fire/res -o "$OUT/res.zip"
"$TOOLS/aapt2" link -o "$OUT/base.apk" -I "$JAR" --manifest fire/AndroidManifest.xml -A fire/assets ${PACOTE:+--rename-manifest-package "$PACOTE"} "$OUT/res.zip"
javac -nowarn --release 8 -classpath "$JAR" -d "$OUT/classes" fire/*.java
"$TOOLS/d8" --lib "$JAR" --min-api 22 --output "$OUT" $(find "$OUT/classes" -name '*.class')
jar uf "$OUT/base.apk" -C "$OUT" classes.dex
"$TOOLS/zipalign" -f 4 "$OUT/base.apk" "$OUT/aligned.apk"
"$TOOLS/apksigner" sign --ks "$KEYS" --ks-pass pass:karaoke --out "$APK" "$OUT/aligned.apk"
echo "$APK"
