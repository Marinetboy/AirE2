#!/bin/sh
# Użycie: build/build.sh arm|aarch64|mipsel
# Wymaga: pip install ziglang, autoconf automake libtool flex bison pkg-config git
set -e
ARCH=$1
ROOT=$(cd "$(dirname "$0")/.." && pwd)
W=${WORK:-$ROOT/.work}
P=$W/$ARCH/root
case $ARCH in
  arm)     TARGET=arm-linux-gnueabihf.2.25; CPU=-mcpu=generic+v7a+vfp3d16; HOST=arm-linux-gnueabihf; SSL=linux-armv4 ;;
  aarch64) TARGET=aarch64-linux-gnu.2.25;   CPU=;                          HOST=aarch64-linux-gnu;   SSL=linux-aarch64 ;;
  mipsel)  TARGET=mipsel-linux-gnueabihf.2.25; CPU=-mcpu=mips32;           HOST=mipsel-linux-gnu;    SSL=linux-mips32 ;;
  *) echo "nieznana architektura: $ARCH"; exit 1 ;;
esac
mkdir -p "$W/$ARCH" "$P/lib/pkgconfig"
printf '#!/bin/sh\nexec python3 -m ziglang cc -target %s %s "$@"\n' $TARGET "$CPU" > "$W/$ARCH/cc"
printf '#!/bin/sh\nexec python3 -m ziglang ar "$@"\n' > "$W/ar"
printf '#!/bin/sh\nexec python3 -m ziglang ranlib "$@"\n' > "$W/ranlib"
chmod +x "$W/$ARCH/cc" "$W/ar" "$W/ranlib"
export CC=$W/$ARCH/cc AR=$W/ar RANLIB=$W/ranlib

fetch() { # repo tag katalog
  [ -d "$W/src/$3" ] || git clone -q --depth 1 -b $2 https://github.com/$1 "$W/src/$3"
  rm -rf "$W/$ARCH/$3"; cp -r "$W/src/$3" "$W/$ARCH/$3"; cd "$W/$ARCH/$3"
}

if [ ! -f "$P/lib/libssl.a" ]; then
  fetch openssl/openssl openssl-3.5.4 openssl
  ./Configure $SSL --prefix="$P" --libdir=lib no-shared no-tests no-asm no-dso no-engine no-legacy no-docs no-apps $([ $ARCH = mipsel ] && echo -DBROKEN_CLANG_ATOMICS) >/dev/null
  make -j"$(nproc)" build_libs >/dev/null
  make install_dev >/dev/null
fi

fetch alsa-project/alsa-lib v1.2.14 alsa
autoreconf -fi >/dev/null 2>&1
./configure --host=$HOST --prefix="$P" >/dev/null
make -j"$(nproc)" >/dev/null 2>&1; make install >/dev/null 2>&1

fetch hyperrealm/libconfig v1.7.3 libconfig
autoreconf -fi >/dev/null 2>&1
./configure --host=$HOST --prefix="$P" --disable-cxx --disable-examples --disable-tests --disable-doc LDFLAGS=-s >/dev/null
make -C lib -j"$(nproc)" libconfig.la >/dev/null 2>&1
mkdir -p "$P/include"; cp lib/libconfig.h "$P/include/"; cp -P lib/.libs/libconfig.so* "$P/lib/"
sed "s|^prefix=.*|prefix=$P|" lib/libconfig.pc > "$P/lib/pkgconfig/libconfig.pc"

fetch rpm-software-management/popt popt-1.19-release popt
autoreconf -fi >/dev/null 2>&1
./configure --host=$HOST --prefix="$P" --disable-shared --enable-static >/dev/null
make -j"$(nproc)" >/dev/null 2>&1; make install >/dev/null 2>&1

fetch mikebrady/shairport-sync 4.3.7 shairport
autoreconf -fi >/dev/null 2>&1
PKG_CONFIG_LIBDIR=$P/lib/pkgconfig CPPFLAGS=-I$P/include LDFLAGS="-L$P/lib -s" LIBS="-ldl -lpthread" \
  ./configure --host=$HOST --sysconfdir=/etc --with-alsa --with-ssl=openssl --with-external-mdns --with-metadata >/dev/null
make -j"$(nproc)" CXX="$CC" >/dev/null 2>&1

OUT=$ROOT/plugin/bin/$ARCH
mkdir -p "$OUT"
cp shairport-sync "$OUT/"
cp -L "$P/lib/libconfig.so.11" "$OUT/"
$CC -O2 -s "$ROOT/build/render.c" -o "$OUT/render" -lm
chmod +x "$OUT/shairport-sync" "$OUT/render"
echo "gotowe: $OUT"
