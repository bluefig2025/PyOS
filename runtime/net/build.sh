#!/bin/bash
set -euo pipefail
mkdir -p build/net build/lwip
file="$PYOS_TOOLCHAIN/lwip-2.2.1.tar.xz"
if [[ ! -f $file ]]; then
  curl -fsSL --retry 3 https://deb.debian.org/debian/pool/main/l/lwip/lwip_2.2.1+dfsg1.orig.tar.xz -o "$file.download"
  mv "$file.download" "$file"
fi
echo "83729c274c499d3348e9fbbe043a3113f3fa8953e7efddc7c21c7fcbb1f2b7b1  $file" | sha256sum -c -
if [[ ! -f build/lwip/COPYING ]];then tar xf "$file" --strip-components=1 -C build/lwip;fi
cp build/lwip/COPYING build/runtime-licenses/LWIP.txt
for src in build/lwip/src/{core/*.c,core/ipv4/*.c,netif/ethernet.c};do
  obj=build/net/$(basename "$src" .c).o
  if [[ ! -e $obj || $src -nt $obj || runtime/net/lwipopts.h -nt $obj || runtime/net/arch/cc.h -nt $obj ]];then
    "$PYOS_TOOLCHAIN/sysroot/bin/musl-gcc" -Iruntime/net -Ibuild/lwip/src/include -Os -mno-red-zone -fno-pie -fno-stack-protector -ffunction-sections -fdata-sections -c "$src" -o "$obj"
  fi
done
ar rcs build/net/net.a build/net/*.o
