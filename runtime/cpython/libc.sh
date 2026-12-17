#!/bin/bash
# Build a distinct target libc. The host tools still use the normal musl ABI.
set -euo pipefail
cd "$PYOS_TOOLCHAIN"
if [[ ! -e guest/config.mak ]]; then
 mkdir -p guest
 tar xf musl.tar.gz -C guest --strip-components=1
 cd guest
 python3 - <<'PY'
from pathlib import Path
p = Path('arch/x86_64/syscall_arch.h')
header = ['#define __SYSCALL_LL_E(x) (x)', '#define __SYSCALL_LL_O(x) (x)',
          'long pyos_call(long,long,long,long,long,long,long);']
for n in range(7):
    args = ['n'] + ['a%d' % i for i in range(n)]
    header.append('static inline long __syscall%d(%s) { return pyos_call(%s); }' %
                  (n, ','.join('long '+a for a in args), ','.join(args + ['0']*(6-n))))
p.write_text('\n'.join(header)+'\n#define IPC_64 0\n')
# No native pthread creation, Linux cancellation path or Linux TLS syscall.
for fn in ['__set_thread_area', 'clone', 'syscall_cp']:
    path=Path('src/thread/x86_64')/(fn+'.s')
    path.write_text('.section .note.GNU-stack,"",%progbits\n')
PY
 ./configure --disable-shared CFLAGS="-Os -mno-red-zone -fPIC -fno-stack-protector -ffunction-sections -fdata-sections"
else
 cd guest
fi
make -s -j"$JOBS" lib/libc.a
