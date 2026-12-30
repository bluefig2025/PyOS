#!/bin/bash
set -euo pipefail
jobs=${JOBS:-12}
src="$PYOS_TOOLCHAIN"
mkdir -p "$src"
cd "$src"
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
