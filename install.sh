#!/bin/sh
# Instalator AirE2, uruchamiany na dekoderze
API=https://api.github.com/repos/Marinetboy/AirE2/releases/latest
NAME=enigma2-plugin-extensions-aire2.ipk

fail() { echo "$1"; exit 1; }

get() { # adres plik
  if command -v curl >/dev/null 2>&1; then curl -fsSL -o "$2" "$1"; else wget -q -O "$2" "$1"; fi
}

D=$(mktemp -d /tmp/aire2.XXXXXX) || fail "Nie można utworzyć katalogu w /tmp."
ASK=/tmp/.aire2-terminal
# sprząta po sobie także wtedy, gdy coś się nie uda
clean() {
  rm -rf "$D"
  rm -f $ASK
  [ "$0" = /tmp/install.sh ] && rm -f /tmp/install.sh
}
trap clean EXIT
trap 'exit 1' INT TERM HUP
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
# z terminalem pytamy tutaj, bez niego okno pojawi się na telewizorze
TTY=
if (: < /dev/tty) 2>/dev/null; then TTY=1; touch $ASK; fi
opkg update
opkg install --force-reinstall "$D/$NAME" || fail "Instalacja nieudana. Komunikat opkg jest powyżej."
[ -n "$TTY" ] || exit 0
printf "Gotowe. Zrestartować teraz E2? [t/N] "
read -r ANSWER < /dev/tty
case $ANSWER in
  t|T|tak|TAK|Tak|y|Y) init 4; sleep 3; init 3 ;;
  *) echo "Zrestartuj E2 później (Menu > Restart GUI)." ;;
esac
