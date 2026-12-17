static inline long call(long op, long a, long b) {
  __asm__ volatile("int $0x80" : "+a"(op) : "D"(a), "S"(b) : "memory", "cc");
  return op;
}
static __attribute__((noreturn)) void finish(int status) {
  call(SYS_EXIT, status, 0);
  __builtin_trap();
}
