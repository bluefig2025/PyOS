#!/bin/bash
# Use the same validated CPython tarball as the kernel. Build the t ABI separately.
set -euo pipefail
root="$PYOS_TOOLCHAIN/free313"
test -f "$root/ready" && exit 0
mkdir -p "$root"
cd "$root"
tar xf ../python.tar.xz
cd Python-3.13.5
./configure --prefix=/usr --disable-gil --enable-shared --without-ensurepip --disable-test-modules CFLAGS="-O2 -g0"
make -s -j"$JOBS" all
touch "$root/ready"
