#!/bin/sh
# Użycie: sh build/build.sh arm|aarch64|mipsel
# Wymaga: pip install ziglang, autoconf automake libtool autopoint flex bison pkg-config git
set -e
ARCH=$1
ROOT=$(cd "$(dirname "$0")/.." && pwd)
W=${WORK:-$ROOT/.work}
P=$W/$ARCH/root
case $ARCH in
  arm)     TARGET=arm-linux-gnueabihf.2.25; CPU=-mcpu=generic+v7a+vfp3d16; HOST=arm-linux-gnueabihf; SSL=linux-armv4; FF=arm ;;
  aarch64) TARGET=aarch64-linux-gnu.2.25;   CPU=;                          HOST=aarch64-linux-gnu;   SSL=linux-aarch64; FF=aarch64 ;;
  mipsel)  TARGET=mipsel-linux-gnueabihf.2.25; CPU=-mcpu=mips32;           HOST=mipsel-linux-gnu;    SSL=linux-mips32; FF=mipsel ;;
  *) echo "nieznana architektura: $ARCH"; exit 1 ;;
esac
mkdir -p "$W/src" "$W/$ARCH" "$P/lib/pkgconfig" "$P/include"
# shellcheck disable=SC2016
{
  printf '#!/bin/sh\nexec python3 -m ziglang cc -target %s %s "$@"\n' "$TARGET" "$CPU" > "$W/$ARCH/cc"
  printf '#!/bin/sh\nexec python3 -m ziglang ar "$@"\n' > "$W/ar"
  printf '#!/bin/sh\nexec python3 -m ziglang ranlib "$@"\n' > "$W/ranlib"
}
chmod +x "$W/$ARCH/cc" "$W/ar" "$W/ranlib"
export CC="$W/$ARCH/cc" AR="$W/ar" RANLIB="$W/ranlib"

# ochrona stosu, kod niezależny od adresu (PIE), sprawdzane funkcje libc
HARD="-O2 -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=2 -ffunction-sections -fdata-sections"
LINK="-pie -Wl,-z,relro,-z,now,-z,noexecstack -Wl,--gc-sections -s"

SSP=$W/$ARCH/ssp.o
# shellcheck disable=SC2086
"$CC" $HARD -c "$ROOT/build/ssp.c" -o "$SSP"

log() { # nazwa polecenie... : pokazuje koniec logu tylko przy błędzie
  L=$W/$ARCH/$1.log; shift
  "$@" >> "$L" 2>&1 || { tail -40 "$L"; echo "BŁĄD: $* (log: $L)"; exit 1; }
}

fetch() { # repo tag commit katalog
  if [ ! -d "$W/src/$4" ]; then
    git -c advice.detachedHead=false clone -q --depth 1 -b "$2" "https://github.com/$1" "$W/src/$4"
  fi
  # tag można przesunąć, commitu nie
  GOT=$(git -C "$W/src/$4" rev-parse HEAD)
  [ "$GOT" = "$3" ] || { echo "$4: oczekiwano commitu $3, jest $GOT"; exit 1; }
  rm -rf "${W:?}/$ARCH/$4"; cp -r "$W/src/$4" "$W/$ARCH/$4"; cd "$W/$ARCH/$4"
  rm -rf .git  # inaczej numer wersji dostaje dopisek "dirty"
}

JOBS=$(nproc)

if [ ! -f "$P/lib/libcrypto.a" ]; then
  fetch openssl/openssl openssl-3.5.10 938b2b47eb2a7c2d12fd0f23aa14b560249883ca openssl
  ATOMICS=
  [ "$ARCH" = mipsel ] && ATOMICS=-DBROKEN_CLANG_ATOMICS
  # shellcheck disable=SC2086
  log openssl ./Configure $SSL --prefix="$P" --libdir=lib --openssldir=/etc/ssl no-shared no-tests no-asm no-dso no-engine no-legacy no-docs no-apps $ATOMICS $HARD
  log openssl make -j"$JOBS" build_libs
  log openssl make install_dev
fi

if [ ! -f "$P/lib/libasound.so" ]; then
  fetch alsa-project/alsa-lib v1.2.14 81d70a27136840fa8fb1bec6eb8e04fc1475a380 alsa
  log alsa autoreconf -fi
  log alsa ./configure --host="$HOST" --prefix="$P"
  log alsa make -j"$JOBS"
  log alsa make install
fi

if [ ! -f "$P/lib/libconfig.so.11" ]; then
  fetch hyperrealm/libconfig v1.7.3 525922a6b49ca19235cdf307376e7c9c539d1b93 libconfig
  log libconfig autoreconf -fi
  log libconfig ./configure --host="$HOST" --prefix="$P" --disable-cxx --disable-examples --disable-tests --disable-doc CFLAGS="$HARD" LDFLAGS="-Wl,-z,relro,-z,now,-z,noexecstack -s"
  log libconfig make -C lib -j"$JOBS" libconfig.la
  cp lib/libconfig.h "$P/include/"; cp -P lib/.libs/libconfig.so* "$P/lib/"
  sed "s|^prefix=.*|prefix=$P|" lib/libconfig.pc > "$P/lib/pkgconfig/libconfig.pc"
fi

if [ ! -f "$P/lib/libpopt.a" ]; then
  fetch rpm-software-management/popt popt-1.19-release 916e61045d268f7e37ade5ec047eb77e8299e6ad popt
  log popt autoreconf -fi
  log popt ./configure --host="$HOST" --prefix="$P" --disable-shared --enable-static --disable-nls CFLAGS="$HARD"
  log popt make -j"$JOBS"
  log popt make install
fi

# z FFmpeg tylko dekoder ALAC i PCM oraz zmiana próbkowania
if [ ! -f "$P/lib/libavcodec.a" ]; then
  fetch FFmpeg/FFmpeg n8.1.4 b591b1fc0f69af869a2462963b96ef8aeeb456b6 ffmpeg
  log ffmpeg ./configure --prefix="$P" --enable-cross-compile --target-os=linux --arch=$FF \
    --cc="$CC" --ar="$AR" --ranlib="$RANLIB" --nm=nm --pkg-config=false --disable-stripping \
    --disable-everything --disable-autodetect --disable-programs --disable-doc --disable-network \
    --disable-avdevice --disable-avfilter --disable-swscale --disable-asm --disable-debug \
    --enable-pic --enable-decoder=alac,pcm_s16be --extra-cflags="$HARD"
  # zig ma funkcję sysctl w glibc 2.25, ale nie ma jej nagłówka
  sed -i 's/^#define HAVE_SYSCTL 1/#define HAVE_SYSCTL 0/' config.h
  log ffmpeg make -j"$JOBS"
  log ffmpeg make install
fi

fetch mikebrady/shairport-sync 5.8.2 28b969a4137090d59c7fc8c18c2e1665d6ef7822 shairport
log shairport autoreconf -fi
log shairport env PKG_CONFIG="pkg-config --static" PKG_CONFIG_LIBDIR="$P/lib/pkgconfig" \
  CFLAGS="$HARD" CPPFLAGS="-I$P/include" LDFLAGS="-L$P/lib $LINK" LIBS="$SSP -ldl -lpthread -lm" \
  ./configure --host="$HOST" --sysconfdir=/etc --with-alsa --with-ssl=openssl --with-external-mdns --with-metadata --with-ffmpeg
log shairport make -j"$JOBS" CXX="$CC"

OUT=$ROOT/plugin/AirE2/bin/$ARCH
mkdir -p "$OUT"
cp shairport-sync "$OUT/"
cp -L "$P/lib/libconfig.so.11" "$OUT/"
# animacja tła na ARM liczy się po cztery wartości naraz (NEON); render.c sprawdza, czy procesor to ma
NEON=
[ "$ARCH" = arm ] && NEON=-mcpu=generic+v7a+neon
# shellcheck disable=SC2086
"$CC" $HARD -O3 -ffast-math $NEON -c "$ROOT/build/lava.c" -o "$W/$ARCH/lava.o"
# shellcheck disable=SC2086
"$CC" $HARD $LINK "$ROOT/build/render.c" "$W/$ARCH/lava.o" "$SSP" -o "$OUT/render" -lm
chmod 755 "$OUT/shairport-sync" "$OUT/render"
echo "gotowe: $OUT"
