#!/bin/sh
# Użycie: sh build/ipk.sh   (numer wersji jest w plugin/AirE2/version.py)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VER=$(sed -n "s/^VERSION = '\([0-9.]*\)'.*/\1/p" "$ROOT/plugin/AirE2/version.py")
[ -n "$VER" ] || { echo "Nie ma numeru wersji w plugin/AirE2/version.py"; exit 1; }
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
DEST=$T/data/usr/lib/enigma2/python/Plugins/Extensions
mkdir -p "$DEST" "$T/control" "$ROOT/dist"
cp -r "$ROOT/plugin/AirE2" "$DEST/"
find "$T/data" -name '__pycache__' -prune -exec rm -rf {} +
find "$T/data" -name '*.pyc' -exec rm -f {} +
# nie polegamy na trybach z git: aplikacja GitHub i zip je gubią
find "$T/data" -type d -exec chmod 755 {} +
find "$T/data" -type f -exec chmod 644 {} +
for arch in arm aarch64 mipsel; do
  for program in shairport-sync render; do
    f=$DEST/AirE2/bin/$arch/$program
    [ -s "$f" ] || { echo "Brakuje $f, najpierw: sh build/build.sh $arch"; exit 1; }
    chmod 755 "$f"
  done
done
cat > "$T/control/control" <<END
Package: enigma2-plugin-extensions-aire2
Version: $VER
Architecture: all
Depends: avahi-daemon, avahi-utils, libasound2
Section: extra
Priority: optional
Maintainer: AirE2
Description: Muzyka z iPhone'a na dekoderze Enigma2 (AirPlay)
END
cat > "$T/control/preinst" <<'END'
#!/bin/sh
# zatrzymuje tylko odbiornik tej wtyczki, inne shairport-sync zostają
ours() {
  for p in /proc/[0-9]*; do
    case "$(tr '\0' ' ' < "$p/cmdline" 2>/dev/null)" in
      /usr/lib/enigma2/python/Plugins/Extensions/AirE2/bin/*) echo "${p#/proc/}" ;;
    esac
  done
}
PIDS=$(ours)
if [ -n "$PIDS" ]; then
  kill $PIDS 2>/dev/null
  sleep 2
  PIDS=$(ours)
  [ -n "$PIDS" ] && kill -9 $PIDS 2>/dev/null
fi
for old in airplaypl e2air; do
  [ -f /etc/enigma2/$old.json ] && [ ! -f /etc/enigma2/aire2.json ] && cp /etc/enigma2/$old.json /etc/enigma2/aire2.json
done
exit 0
END
cat > "$T/control/postinst" <<'END'
#!/bin/sh
D=/usr/lib/enigma2/python/Plugins/Extensions
rm -rf "$D/AirE2/__pycache__" "$D"/AirE2/*.pyc "$D"/AirE2/*.pyo
# porządek w /tmp: wgrana paczka, instalator i pliki po wersji 1.0
rm -f /tmp/enigma2-plugin-extensions-aire2*.ipk /tmp/aire2.ipk /tmp/aire2.pipe /tmp/aire2.cover /tmp/aire2.png /tmp/aire2.pid /tmp/aire2.log
grep -q "Instalator AirE2" /tmp/install.sh 2>/dev/null && rm -f /tmp/install.sh
for old in AirPlayPL E2Air; do
  [ -d "$D/$old" ] && echo "Masz jeszcze starą wtyczkę $old. Możesz ją usunąć: rm -r $D/$old"
done
[ -x /etc/init.d/avahi-daemon ] && /etc/init.d/avahi-daemon start >/dev/null 2>&1
echo "AirE2 zainstalowany. Zrestartuj GUI dekodera."
# O restart pyta: wtyczka (gdy to ona aktualizuje), install.sh w terminalu albo okno na telewizorze.
if [ ! -e /tmp/aire2/update.ipk ] && [ ! -e /tmp/.aire2-terminal ]; then
  F=/tmp/.aire2-restart
  touch $F
  # Działające AirE2 1.2 lub nowsze zabiera ten plik i samo pyta. Gdy nikt go nie zabrał, próbujemy OpenWebif.
  (
    sleep 10
    [ -e $F ] || exit 0
    rm -f $F
    W=http://127.0.0.1/web
    wget -q -O - "$W/message?type=0&timeout=60&text=AirE2%20jest%20zainstalowane.%20Zrestartowa%C4%87%20teraz%20E2%3F" >/dev/null 2>&1 || exit 0
    n=0
    while [ $n -lt 32 ]; do
      sleep 2
      case "$(wget -q -O - "$W/messageanswer?getanswer=now" 2>/dev/null)" in
        *YES*|*TAK*) wget -q -O - "$W/powerstate?newstate=3" >/dev/null 2>&1; break ;;
        *" NO!"*|*NIE!*) break ;;
      esac
      n=$((n+1))
    done
  ) >/dev/null 2>&1 </dev/null &
fi
exit 0
END
chmod 755 "$T/control/preinst" "$T/control/postinst"
chmod 644 "$T/control/control"
# stałe daty i kolejność: z tego samego kodu wychodzi ta sama suma SHA-256
pack() {
  tar -C "$T/$1" --sort=name --mtime=@1767225600 --owner=0 --group=0 --numeric-owner --format=gnu -cf - . | gzip -n -9 > "$T/$1.tar.gz"
}
pack data
pack control
echo 2.0 > "$T/debian-binary"
OUT=$ROOT/dist/enigma2-plugin-extensions-aire2.ipk
rm -f "$OUT"
(cd "$T" && ar rcD "$OUT" debian-binary control.tar.gz data.tar.gz)
echo "$OUT"
echo "wersja: $VER"
echo "SHA-256: $(sha256sum "$OUT" | cut -d' ' -f1)"
