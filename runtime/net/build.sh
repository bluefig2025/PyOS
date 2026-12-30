#!/bin/bash
set -euo pipefail
mkdir -p build/net build/lwip
file="$PYOS_TOOLCHAIN/lwip-2.2.1.tar.xz"
if [[ ! -f build/lwip/COPYING ]];then tar xf "$file" --strip-components=1 -C build/lwip;fi
cp build/lwip/COPYING build/runtime-licenses/LWIP.txt
for src in build/lwip/src/{core/*.c,core/ipv4/*.c,core/ipv6/*.c,netif/ethernet.c};do
  obj=build/net/$(basename "$src" .c).o
  if [[ ! -e $obj || $src -nt $obj || runtime/net/build.sh -nt $obj || runtime/net/lwipopts.h -nt $obj || runtime/net/arch/cc.h -nt $obj ]];then
    "$PYOS_TOOLCHAIN/sysroot/bin/musl-gcc" -Iruntime/net -Ibuild/lwip/src/include -Os -mno-red-zone -fPIE -fno-stack-protector -ffunction-sections -fdata-sections -c "$src" -o "$obj"
  fi
done
ar rcs build/net/net.a build/net/*.o
