#!/bin/sh
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VER=${1:-1.0.0}
T=$(mktemp -d)
DEST=$T/data/usr/lib/enigma2/python/Plugins/Extensions
mkdir -p "$DEST" "$T/control" "$ROOT/dist"
cp -r "$ROOT/plugin/AirE2" "$DEST/"
find "$T/data" -name '__pycache__' -prune -exec rm -rf {} +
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
killall shairport-sync shairport-ssl11 shairport-ssl3 2>/dev/null
rm -rf /usr/lib/enigma2/python/Plugins/Extensions/AirE2 /usr/lib/enigma2/python/Plugins/Extensions/AirPlayPL /usr/lib/enigma2/python/Plugins/Extensions/E2Air
for old in airplaypl e2air; do
  [ -f /etc/enigma2/$old.json ] && [ ! -f /etc/enigma2/aire2.json ] && mv /etc/enigma2/$old.json /etc/enigma2/aire2.json
done
exit 0
END
cat > "$T/control/postinst" <<'END'
#!/bin/sh
[ -x /etc/init.d/avahi-daemon ] && /etc/init.d/avahi-daemon start >/dev/null 2>&1
echo "AirE2 zainstalowany. Zrestartuj GUI dekodera."
exit 0
END
chmod 755 "$T/control/preinst" "$T/control/postinst"
tar -C "$T/data" --owner=0 --group=0 -czf "$T/data.tar.gz" .
tar -C "$T/control" --owner=0 --group=0 -czf "$T/control.tar.gz" .
echo 2.0 > "$T/debian-binary"
OUT=$ROOT/dist/enigma2-plugin-extensions-aire2_all.ipk
rm -f "$OUT"
(cd "$T" && ar rc "$OUT" debian-binary control.tar.gz data.tar.gz)
rm -rf "$T"
echo "$OUT"
