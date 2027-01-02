#!/bin/sh
# Instalator AirE2, uruchamiany na dekoderze
API=https://api.github.com/repos/Marinetboy/AirE2/releases/latest
NAME=enigma2-plugin-extensions-aire2.ipk

fail() { echo "$1"; exit 1; }

get() { # adres plik
  if command -v curl >/dev/null 2>&1; then curl -fsSL -o "$2" "$1"; else wget -q -O "$2" "$1"; fi
}

D=$(mktemp -d /tmp/aire2.XXXXXX) || fail "Nie można utworzyć katalogu w /tmp."
trap 'rm -rf "$D"' EXIT
get "$API" "$D/release.json" || fail "Nie udało się sprawdzić wydania na GitHubie."
# adres i suma SHA-256 dokładnie tego jednego pliku z wydania
tr ',{}' '\n\n\n' < "$D/release.json" > "$D/lines"
SUM=$(awk -F'"' -v n="$NAME" '$2=="name"{on=($4==n)} on&&$2=="digest"{sub(/^sha256:/,"",$4);print $4;exit}' "$D/lines")
URL=$(awk -F'"' -v n="$NAME" '$2=="browser_download_url"&&$4~("/"n"$"){print $4;exit}' "$D/lines")
case $URL in
  https://github.com/Marinetboy/AirE2/releases/download/*) ;;
  *) fail "W najnowszym wydaniu nie ma pliku $NAME." ;;
esac
[ ${#SUM} -eq 64 ] || fail "GitHub nie podał sumy kontrolnej paczki."
get "$URL" "$D/$NAME" || fail "Nie udało się pobrać paczki."
echo "$SUM  $D/$NAME" | sha256sum -c >/dev/null 2>&1 || fail "Suma kontrolna się nie zgadza. Nic nie zainstalowano."
opkg update
opkg install --force-reinstall "$D/$NAME" || fail "Instalacja nieudana. Komunikat opkg jest powyżej."
echo "Gotowe. Zrestartuj GUI (Menu > Restart GUI)."
