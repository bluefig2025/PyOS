#pragma once
// Private user image occupies one 2 MiB leaf table outside the MMIO window.
#define USER_BASE 0x400000000000ULL
#define USER_RO 0x80000
#define USER_DATA 0xc0000
#define USER_GUARD 0x19f000
#define USER_SOURCE 0x1e0000
#define MESSAGE_SIZE 65536
#define USER_END 0x200000
enum {
  SYS_EXIT,
  SYS_WRITE,
  SYS_PID,
  SYS_TICKS,
  SYS_SLEEP,
  SYS_LINE,
  SYS_CALL,
  SYS_CPU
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
