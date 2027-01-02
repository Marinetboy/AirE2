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
for old in AirPlayPL E2Air; do
  [ -d "$D/$old" ] && echo "Masz jeszcze starą wtyczkę $old. Możesz ją usunąć: rm -r $D/$old"
done
[ -x /etc/init.d/avahi-daemon ] && /etc/init.d/avahi-daemon start >/dev/null 2>&1
echo "AirE2 zainstalowany. Zrestartuj GUI dekodera."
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
