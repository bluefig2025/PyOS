#!/bin/bash
set -euo pipefail
jobs=${JOBS:-12}
src="$PYOS_TOOLCHAIN"
mkdir -p "$src"
cd "$src"
fetch() {
  if [[ ! -f $1 ]]; then curl -fsSL --retry 3 "$3" -o "$1.download"; mv "$1.download" "$1"; fi
  echo "$2  $1" | sha256sum -c -
}
fetch musl.tar.gz a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4 https://deb.debian.org/debian/pool/main/m/musl/musl_1.2.5.orig.tar.gz
fetch python.tar.xz 93e583f243454e6e9e4588ca2c2662206ad961659863277afcdb96801647d640 https://www.python.org/ftp/python/3.13.5/Python-3.13.5.tar.xz
[[ -d Python-3.13.5 ]] || tar xf python.tar.xz
[[ -d musl-1.2.5 ]] || tar xf musl.tar.gz
if [[ ! -x sysroot/bin/musl-gcc ]]; then
  (cd musl-1.2.5
   ./configure --prefix="$src/sysroot" --disable-shared CFLAGS="-Os -mno-red-zone -fPIC -fno-stack-protector"
   make -s -j"$jobs" install)
fi
export CC="$src/sysroot/bin/musl-gcc"
export CFLAGS="-Os -mno-red-zone -fPIC -fno-stack-protector -ffunction-sections -fdata-sections"
export LDFLAGS="-static"
export PKG_CONFIG=/bin/false
cd Python-3.13.5
if [[ ! -e Makefile ]]; then
  sed -i 's/^    MULTIARCH=.*--print-multiarch.*/    MULTIARCH=x86_64-linux-musl/' configure
  ./configure --without-ensurepip --disable-shared --without-mimalloc --without-doc-strings --disable-test-modules --with-pkg-config=no
  sed -i 's/^\*shared\*/\*static\*/' Modules/Setup.stdlib
fi
make -s -j"$jobs" libpython3.13.a python
