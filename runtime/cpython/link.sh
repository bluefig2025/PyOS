#!/bin/bash
set -euo pipefail
base="$PYOS_TOOLCHAIN"
py=$base/Python-3.13.5
port=runtime/cpython
bash runtime/net/build.sh
o=build/cp
mkdir -p "$o"
cc=(gcc -nostdinc -isystem "$base/sysroot/include" -isystem "$(gcc -print-file-name=include)" -I"$py/Include" -I"$py" -Ibuild -Ihal/include -Iruntime/net -Ibuild/lwip/src/include -I"$port" -Os -fno-stack-protector -mno-red-zone -fno-omit-frame-pointer -fno-optimize-sibling-calls -ffunction-sections -fdata-sections -fno-asynchronous-unwind-tables -std=gnu11 -DNDEBUG -Wall)
case "$BUILD_TYPE" in
  debug) cc+=(-Og -g) ;;
  release) cc+=(-O2) ;;
esac
cc+=("-ffile-prefix-map=$base=/toolchain" "-ffile-prefix-map=$PWD=/pyos")
libs=(-Wl,--start-group "$py/libpython3.13.a" "$py/Modules/expat/libexpat.a" "$py/Modules/_decimal/libmpdec/libmpdec.a" "$py/Modules/_hacl/libHacl_Hash_SHA2.a" "$base/guest/lib/libc.a" -lgcc -Wl,--end-group)
link=(gcc -nostdlib -Wl,-z,noexecstack,--no-relax,--gc-sections,--build-id=none)
"$py/python" "$port/freeze.py"
for role in system program; do
 "${cc[@]}" -fPIC -c "$o/$role.S" -o "$o/$role-blob.o"
 "${cc[@]}" -fPIC -c "$o/$role.c" -o "$o/$role-table.o"
 for f in start platform; do
   opts=(-fPIC)
   if [ "$role" = program ]; then opts+=(-DUSER); fi
   "${cc[@]}" "${opts[@]}" -c "$port/$f.c" -o "$o/$role-$f.o"
 done
done
"${cc[@]}" -fPIC -DUSER -c "$port/program.c" -o "$o/program-main.o"
"${link[@]}" -no-pie -Wl,-T,"$port/user.ld",-Map,"$o/user.map" -o "$o/user.elf" "$o"/program-*.o "${libs[@]}"
objcopy -O binary "$o/user.elf" "$o/user.bin"
(cd "$o" && objcopy -I binary -O elf64-x86-64 -B i386:x86-64 --rename-section .data=.user,alloc,load,readonly,data,contents user.bin user.o)
for f in platform/hal platform/panic interrupts/entry memory/physical process; do
 file=hal/x86_64/$f.c
 if [[ "$f" = interrupts/entry ]]; then file=hal/x86_64/$f.S;fi
 "${cc[@]}" -g -fPIE -mgeneral-regs-only -fno-builtin -c "$file" -o "$o/${f##*/}.o"
done
"${cc[@]}" -g -fPIE -c "$port/module.c" -o "$o/module.o"
"${link[@]}" -static-pie -Wl,-T,hal/x86_64/kernel.ld,-Map,"$o/kernel.map" -o "$o/kernel.linked" "$o"/{panic,process,user,module,hal,physical,entry}.o "$o"/system-*.o build/net/net.a "${libs[@]}"
python3 tools/panic_symbols.py "$o/kernel.linked" "$o/symbols.bin"
objcopy --update-section .panic_symbols="$o/symbols.bin" "$o/kernel.linked" "$o/kernel.elf"
size "$o/kernel.elf" "$o/user.elf"
