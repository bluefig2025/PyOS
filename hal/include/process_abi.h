#pragma once
// Shared, immutable CPython code and frozen modules. Each task owns
// everything from USER_DATA on, including libc, TLS, heap and stack.
#define USER_BASE 0x400000000000ULL
#define USER_RO 0x400000
#define USER_DATA 0x1200000
#define USER_GUARD 0x19ff000
#define USER_SOURCE 0x1be0000
#define MESSAGE_SIZE 65536
#define USER_END 0x1c00000
// Additional private heap above the fixed image, committed in 1 MiB runs.
#define HEAP_CHUNK 0x100000
#define HEAP_CHUNKS 32
enum {
  SYS_EXIT,
  SYS_WRITE,
  SYS_PID,
  SYS_TICKS,
  SYS_SLEEP,
  SYS_LINE,
  SYS_CALL,
  SYS_CPU,
  SYS_TLS,
  SYS_EPOCH,
  SYS_GROW
};
enum {
  SCRIPT,
  PROBE_READ,
  PROBE_WRITE,
  PROBE_EXEC,
  PROBE_GUARD,
  PROBE_COPY,
  PROBE_LOOP,
  REPL,
  SERVICE
};
