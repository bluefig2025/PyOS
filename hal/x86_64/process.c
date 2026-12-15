// Single CPU. No interpreter, GC, device I/O or heap allocation in interrupt
// context.
#include "process.h"
#include "hal.h"
#include "process_abi.h"
#include <string.h>

#define PAGE 4096
#define TABLES 4
#define PAGES (TABLES + USER_END / PAGE)
#define NX (1ULL << 63)
#define PRESENT 1
#define WRITABLE 2
#define USER 4
// Order on the stack in interrupts/entry.S, followed by the CPU's IRET frame.
enum {
  RDI = 9,
  RSI = 10,
  RDX = 11,
  RCX = 12,
  RAX = 14,
  VECTOR = 15,
  ERROR = 16,
  RIP = 17,
  CS = 18,
  FLAGS = 19,
  RSP = 20,
  SS = 21,
  WORDS = 22
};
struct task {
  struct process_info info;
  uint64_t regs[WORDS], root, wake;
  char output[OUTPUT_SIZE];
};
static struct task tasks[PROCESS_LIMIT];
static uint64_t *kernel_root, *kernel_frame;
static uint8_t interrupt_stack[32768] __attribute__((aligned(16)));
static unsigned cursor;
static struct task *current;
static uint32_t next_pid = 100;
static int enabled;
volatile uint64_t user_ticks;
extern const unsigned char _binary_user_bin_start[], _binary_user_bin_end[];

static void switch_root(uint64_t *table) {
  __asm__ volatile("mov %0,%%cr3" ::"r"(table) : "memory");
}
uintptr_t process_init(uint64_t *root) {
  kernel_root = root;
  unsigned a, b, c, d;
  __asm__ volatile("cpuid"
                   : "=a"(a), "=b"(b), "=c"(c), "=d"(d)
                   : "a"(0x80000001), "c"(0));
  if (d & (1U << 20)) {
    __asm__ volatile("rdmsr" : "=a"(a), "=d"(d) : "c"(0xc0000080));
    // NXE enabled, unused fast syscall interface disabled.
    __asm__ volatile("wrmsr" ::"a"((a | 0x800U) & ~1U), "d"(d), "c"(0xc0000080)
                     : "memory");
    enabled = 1;
  }
  return (uintptr_t)(interrupt_stack + sizeof(interrupt_stack));
}

static void map_image(struct task *t) {
  uint64_t *root = (void *)t->root, *pdp = root + 512, *pd = pdp + 512,
           *pt = pd + 512;
  // Only the new branch admits CPL3. Low RAM and MMIO are supervisor only.
  memcpy(root, kernel_root, PAGE);
  root[USER_BASE >> 39] = (uintptr_t)pdp | 7;
  pdp[0] = (uintptr_t)pd | 7;
  pd[0] = (uintptr_t)pt | 7;
  for (unsigned off = 0; off < USER_END; off += PAGE) {
    if (off == USER_GUARD)
      continue;
    uint64_t flags = PRESENT | USER;
    if (off >= USER_RO)
      flags |= NX;
    if (off >= USER_DATA && off < USER_SOURCE)
      flags |= WRITABLE;
    pt[off / PAGE] = (t->root + TABLES * PAGE + off) | flags;
  }
}

int process_spawn(const char *name, const char *source, size_t n,
                  const char *args, size_t arglen, unsigned probe,
                  const char *input, size_t inlen) {
  if (!enabled)
    return -95;
  if (!arglen || arglen > USER_END - USER_SOURCE ||
      n > USER_END - USER_SOURCE - arglen || args[arglen - 1] ||
      inlen > USER_END - USER_SOURCE - arglen - n || probe > REPL)
    return -22;
  if (next_pid > 0x7fffffff)
    return -11;
  unsigned i = 0;
  while (i < PROCESS_LIMIT && tasks[i].info.state != FREE)
    i++;
  if (i == PROCESS_LIMIT)
    return -11;
  size_t len = _binary_user_bin_end - _binary_user_bin_start;
  if (len > USER_GUARD)
    return -22;
  struct task *t = &tasks[i];
  memset(t, 0, sizeof(*t));
  t->root = alloc_pages(PAGES);
  if (!t->root)
    return -12;
  map_image(t);
  char *image = (void *)(t->root + TABLES * PAGE);
  memcpy(image, _binary_user_bin_start, len);
  memcpy(image + USER_SOURCE, source, n);
  memcpy(image + USER_SOURCE + n, args, arglen);
  memcpy(image + USER_SOURCE + n + arglen, input, inlen);
  size_t size = strlen(name);
  if (size >= sizeof(t->info.name))
    size = sizeof(t->info.name) - 1;
  memcpy(t->info.name, name, size);
  t->info.pid = next_pid++;
  t->regs[RIP] = USER_BASE;
  t->regs[RSP] = USER_BASE + USER_SOURCE - 8; // SysV entry alignment
  t->regs[CS] = 0x2b;
  t->regs[SS] = 0x33;
  t->regs[FLAGS] = 0x202;
  t->regs[RDI] = n;
  t->regs[RSI] = probe;
  t->regs[RDX] = arglen;
  t->regs[RCX] = inlen;
  uint64_t flags = irq_save();
  t->info.state = READY;
  irq_restore(flags);
  return t->info.pid;
}

static void terminate(struct task *t, unsigned state, unsigned status) {
  t->info.state = state;
  t->info.status = status;
  release_pages(t->root, PAGES);
  t->root = 0;
}
static int control(uint32_t pid, int reap) {
  uint64_t flags = irq_save();
  int result = -3;
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[i];
    if (t->info.state == FREE || t->info.pid != pid)
      continue;
    if (reap && t->info.state >= EXITED) {
      t->info.state = FREE;
      result = 0;
    } else if (!reap && t->info.state < EXITED) {
      terminate(t, KILLED, 137);
      result = 0;
    } else
      result = -16;
    break;
  }
  irq_restore(flags);
  return result;
}
int process_reap(uint32_t pid) { return control(pid, 1); }
// The REPL sleeps in SYS_LINE until its owner submits a complete statement.
// Write only to its fixed source page through the supervisor mapping.
int process_line(uint32_t pid, const char *source, size_t n) {
  if (n > 16384)
    return -22;
  uint64_t flags = irq_save();
  int result = -3;
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[i];
    if (t->info.state != INPUT || t->info.pid != pid)
      continue;
    memcpy((void *)(t->root + TABLES * PAGE + USER_SOURCE), source, n);
    t->info.length = t->info.dropped = 0;
    t->regs[RAX] = n;
    t->info.state = READY;
    result = 0;
    break;
  }
  irq_restore(flags);
  return result;
}
int process_stop(uint32_t pid) { return control(pid, 0); }
int process_snapshot(unsigned slot, struct process_info *info, char *out) {
  if (slot >= PROCESS_LIMIT)
    return 0;
  uint64_t flags = irq_save();
  struct task *t = &tasks[slot];
  *info = t->info;
  if (out && info->state)
    memcpy(out, t->output, info->length);
  irq_restore(flags);
  return info->state != FREE;
}

// The interrupted supervisor stack remains untouched while the user runs.
// TSS.RSP0 handles traps on a separate, supervisor-only stack.
static uint64_t *resume_kernel(uint64_t *frame) {
  memcpy(current->regs, frame, sizeof(current->regs));
  switch_root(kernel_root);
  current = NULL;
  return kernel_frame;
}
uint64_t *process_tick(uint64_t *frame) {
  if (current) {
    user_ticks++;
    current->info.preemptions++;
    return resume_kernel(frame);
  }
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[cursor];
    cursor = (cursor + 1) % PROCESS_LIMIT;
    if (t->info.state == SLEEPING && timer_ticks >= t->wake)
      t->info.state = READY;
    if (t->info.state != READY)
      continue;
    kernel_frame = frame;
    current = t;
    t->info.slices++;
    switch_root((void *)t->root);
    return t->regs;
  }
  return frame;
}

// Translate through the owned physical allocation, never dereference a user
// pointer directly. The only hole inside the private mapping is the guard.
static long write_output(struct task *t, uint64_t ptr, uint64_t n) {
  if (n > 1024)
    return -22;
  if (!n)
    return 0;
  uint64_t off = ptr - USER_BASE;
  if (off > USER_END - n || (off < USER_GUARD + PAGE && off + n > USER_GUARD))
    return -14;
  size_t room = OUTPUT_SIZE - t->info.length;
  size_t copy = n < room ? n : room;
  memcpy(t->output + t->info.length, (void *)(t->root + TABLES * PAGE + off),
         copy);
  t->info.length += copy;
  if (t->info.dropped <= UINT32_MAX - (n - copy))
    t->info.dropped += n - copy;
  return n;
}
uint64_t *process_trap(uint64_t *frame) {
  struct task *t = current;
  if (!t)
    panic("user trap without process");
  unsigned vector = frame[VECTOR];
  if (vector != 128) {
    t->info.rip = frame[RIP];
    t->info.error = frame[ERROR];
    if (vector == 14)
      __asm__ volatile("mov %%cr2,%0" : "=r"(t->info.fault_at));
    uint64_t *resume = resume_kernel(frame);
    terminate(t, FAULTED, 128 + vector);
    return resume;
  }
  uint64_t a = frame[RDI];
  long result = -38;
  switch (frame[RAX]) {
  case SYS_EXIT: {
    uint64_t *resume = resume_kernel(frame);
    terminate(t, EXITED, a & 255);
    return resume;
  }
  case SYS_WRITE:
    result = write_output(t, a, frame[RSI]);
    break;
  case SYS_PID:
    result = t->info.pid;
    break;
  case SYS_TICKS:
    result = timer_ticks * 10;
    break;
  case SYS_LINE:
    t->info.state = INPUT;
    return resume_kernel(frame);
  case SYS_SLEEP:
    if (a > 86400000) {
      result = -22;
      break;
    }
    frame[RAX] = 0;
    t->wake = timer_ticks + (a + 9) / 10;
    t->info.state = SLEEPING;
    return resume_kernel(frame);
  }
  frame[RAX] = result;
  return frame;
}
