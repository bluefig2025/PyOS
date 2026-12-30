// No interpreter, GC, device I/O or heap allocation in interrupt
// context.
#include "process.h"
#include "hal.h"
#include "process_abi.h"
#include <string.h>

#define PAGE 4096
#define TABLES (3 + (USER_END + HEAP_CHUNK * HEAP_CHUNKS) / 0x200000)
#define PAGES (TABLES + (USER_END - USER_DATA) / PAGE)
struct context_ext {
  uint64_t fs;
  unsigned char fp[512] __attribute__((aligned(16)));
};
static void set_fs(uint64_t base) {
  __asm__ volatile("wrmsr" ::"c"(0xc0000100), "a"((uint32_t)base),
                   "d"((uint32_t)(base >> 32))
                   : "memory");
}
static void save_ext(struct context_ext *ext) {
  unsigned low, high;
  __asm__ volatile("fxsave64 %0" : "=m"(ext->fp));
  __asm__ volatile("rdmsr" : "=a"(low), "=d"(high) : "c"(0xc0000100));
  ext->fs = ((uint64_t)high << 32) | low;
}
static void load_ext(struct context_ext *ext) {
  set_fs(ext->fs);
  __asm__ volatile("fxrstor64 %0" ::"m"(ext->fp));
}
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
  struct context_ext ext;
  struct process_info info;
  uint64_t regs[WORDS], root, wake;
  unsigned running, cancel, chunks, app;
  uint64_t extra[HEAP_CHUNKS];
  size_t message_len;
  char *message;
  char output[OUTPUT_SIZE];
};
static struct task tasks[PROCESS_LIMIT];
// A batch shares its owner's CR3 but has one register file per processor.
// Only the owner releases page tables, after all lanes have switched back.
static struct task lanes[CPU_LIMIT];
static uint64_t *kernel_root;
static struct cpu {
  struct context_ext ext;
  uint64_t *kernel_frame;
  struct task *current;
  uint64_t ticks;
} cpus[CPU_LIMIT];
static unsigned char queue_lock;
static uint64_t lock(void) {
  uint64_t flags = irq_save();
  while (__atomic_test_and_set(&queue_lock, __ATOMIC_ACQUIRE))
    __asm__ volatile("pause");
  return flags;
}
static void unlock(uint64_t flags) {
  __atomic_clear(&queue_lock, __ATOMIC_RELEASE);
  irq_restore(flags);
}
uint64_t cpu_ticks(unsigned id) {
  return id < CPU_LIMIT ? __atomic_load_n(&cpus[id].ticks, __ATOMIC_RELAXED)
                        : 0;
}
static uint8_t interrupt_stack[32768] __attribute__((aligned(16)));
static unsigned cursor;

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
    // Enable NXE. cpu_tables installs the syscall gate after loading the GDT.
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
  for (unsigned i = 0; i < TABLES - 3; i++)
    pd[i] = (uintptr_t)(pt + 512 * i) | 7;
  for (unsigned off = 0; off < USER_END; off += PAGE) {
    if (off == USER_GUARD)
      continue;
    uint64_t flags = PRESENT | USER;
    if (off >= USER_RO)
      flags |= NX;
    if (off >= USER_DATA && off < USER_SOURCE)
      flags |= WRITABLE;
    uint64_t page = off < USER_DATA ? (uintptr_t)_binary_user_bin_start + off
                                    : t->root + TABLES * PAGE + off - USER_DATA;
    pt[off / PAGE] = page | flags;
  }
}

int process_spawn(const char *name, const char *source, size_t n,
                  const char *args, size_t arglen, unsigned probe,
                  const char *input, size_t inlen) {
  if (!enabled)
    return -95;
  if (!arglen || arglen > USER_END - USER_SOURCE ||
      n > USER_END - USER_SOURCE - arglen || args[arglen - 1] ||
      inlen > USER_END - USER_SOURCE - arglen - n || probe > SERVICE)
    return -22;
  if (next_pid > 0x7fffffff)
    return -11;
  uint64_t saved = lock();
  unsigned i = 0;
  while (i < PROCESS_LIMIT && tasks[i].info.state != FREE)
    i++;
  unlock(saved);
  if (i == PROCESS_LIMIT)
    return -11;
  size_t len = _binary_user_bin_end - _binary_user_bin_start;
  if (len < USER_DATA || len > USER_GUARD ||
      ((uintptr_t)_binary_user_bin_start & (PAGE - 1)))
    return -22;
  struct task *t = &tasks[i];
  // Only the BSP creates processes. Keep the slot invisible until publish.
  saved = lock();
  memset(t, 0, sizeof(*t));
  unlock(saved);
  t->root = alloc_pages(PAGES);
  if (!t->root)
    return -12;
  map_image(t);
  char *image = (void *)(t->root + TABLES * PAGE);
  memcpy(image, _binary_user_bin_start + USER_DATA, len - USER_DATA);
  // Default x87 control word and SSE MXCSR, empty register file.
  t->ext.fp[0] = 0x7f;
  t->ext.fp[1] = 3;
  t->ext.fp[24] = 0x80;
  t->ext.fp[25] = 0x1f;
  memcpy(image + (USER_SOURCE - USER_DATA), source, n);
  memcpy(image + (USER_SOURCE - USER_DATA) + n, args, arglen);
  memcpy(image + (USER_SOURCE - USER_DATA) + n + arglen, input, inlen);
  size_t size = strlen(name);
  if (size >= sizeof(t->info.name))
    size = sizeof(t->info.name) - 1;
  memcpy(t->info.name, name, size);

  t->regs[RIP] = USER_BASE;
  t->regs[RSP] = USER_BASE + USER_SOURCE - 8; // SysV entry alignment
  t->regs[CS] = 0x2b;
  t->regs[SS] = 0x33;
  t->regs[FLAGS] = 0x202;
  t->regs[RDI] = n;
  t->regs[RSI] = probe;
  t->regs[RDX] = arglen;
  t->regs[RCX] = inlen;
  uint64_t flags = lock();
  t->info.service = probe == SERVICE;
  t->info.pid = next_pid++;
  t->info.state = READY;
  unlock(flags);
  return t->info.pid;
}

// One PML4 slot per application.  Most Chromium reservations contain no
// committed memory. Allocate directories and leaf tables on demand only.
#define APP_PAGES 2
#define ADDRESS 0x000ffffffffff000ULL
#define SYSV 0x200
#define SHM_START (APP_SIZE - (256UL << 20))
#define SHM_BYTES (8UL << 20)
#define SHM_SLOTS 16
// The physical allocator only returns frames below 4 GiB.
static uint32_t references[1 << 20];

static uint64_t *table(uint64_t *entry, int create) {
  if (!*entry && create) {
    uint64_t phys = alloc_pages(1);
    if (phys)
      *entry = phys | USER | WRITABLE | PRESENT;
  }
  return (void *)(*entry & ADDRESS);
}

static uint64_t *leaf(struct task *t, uint64_t off, int create) {
  uint64_t *pdp = (void *)(t->root + PAGE);
  uint64_t *pd = table(pdp + (off >> 30), create);
  return pd ? table(pd + ((off >> 21) & 511), create) : NULL;
}

uint64_t app_new_frame(void) {
  uint64_t page = alloc_pages(1);
  if (page)
    references[page / PAGE] = 1;
  return page;
}

static void frame_drop(uint64_t entry) {
  uint64_t page = entry & ADDRESS;
  if (page && !(entry & SYSV) && !--references[page / PAGE])
    release_pages(page, 1);
}

static void clear_space(struct task *t) {
  uint64_t *pdp = (void *)(t->root + PAGE);
  for (unsigned g = 0; g < 512; ++g) {
    uint64_t *pd = table(pdp + g, 0);
    if (!pd)
      continue;
    for (unsigned b = 0; b < 512; ++b) {
      uint64_t *pt = table(pd + b, 0);
      if (!pt)
        continue;
      for (unsigned j = 0; j < 512; ++j)
        frame_drop(pt[j]);
      release_pages((uintptr_t)pt, 1);
    }
    release_pages((uintptr_t)pd, 1);
    pdp[g] = 0;
  }
}
static void terminate(struct task *t, unsigned state, unsigned status) {
  t->info.state = state;
  t->info.status = status;
  while (t->chunks)
    release_pages(t->extra[--t->chunks], HEAP_CHUNK / PAGE);
  if (t->app)
    clear_space(t);
  release_pages(t->root, t->app ? APP_PAGES : PAGES);
  t->root = 0;
}
static int control(uint32_t pid, int reap) {
  uint64_t flags = lock();
  int result = -3;
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[i];
    if (t->info.state == FREE || t->info.pid != pid)
      continue;
    if (reap && t->info.state >= EXITED) {
      t->info.state = FREE;
      result = 0;
    } else if (!reap && t->info.state < EXITED) {
      if (t->running) {
        // The owner must leave its CR3 before anyone releases the pages.
        t->cancel = 1;
        do {
          unlock(flags);
          __asm__ volatile("pause");
          flags = lock();
        } while (t->running);
      } else
        terminate(t, KILLED, 137);
      result = 0;
    } else
      result = -16;
    break;
  }
  unlock(flags);
  return result;
}
int process_reap(uint32_t pid) { return control(pid, 1); }
// The REPL sleeps in SYS_LINE until its owner submits a complete statement.
// Write only to its fixed source page through the supervisor mapping.
int process_line(uint32_t pid, const char *source, size_t n) {
  if (n > 16384)
    return -22;
  uint64_t flags = lock();
  int result = -3;
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[i];
    if (t->app || t->info.state != INPUT || t->info.pid != pid)
      continue;
    memcpy((void *)(t->root + TABLES * PAGE + (USER_SOURCE - USER_DATA)),
           source, n);
    t->info.length = t->info.dropped = 0;
    t->regs[RAX] = n;
    t->info.state = READY;
    result = 0;
    break;
  }
  unlock(flags);
  return result;
}
int process_stop(uint32_t pid) { return control(pid, 0); }
int process_snapshot(unsigned slot, struct process_info *info, char *out) {
  if (slot >= PROCESS_LIMIT)
    return 0;
  uint64_t flags = lock();
  struct task *t = &tasks[slot];
  *info = t->info;
  if (out && info->state)
    memcpy(out, t->output, info->length);
  unlock(flags);
  return info->state != FREE;
}

// Only the supervising interpreter can inspect a blocked request. The caller
// cannot race its reply or change addresses while it is off the run queue.
long process_message(uint32_t pid, char *data, size_t n, int reply) {
  uint64_t flags = lock();
  long result = -3;
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[i];
    if (t->app || t->info.pid != pid || t->info.state != REQUEST)
      continue;
    if (!reply) {
      result = t->message_len;
      memcpy(data, t->message, result);
    } else if (n > MESSAGE_SIZE)
      result = -22;
    else {
      memcpy(t->message, data, n);
      t->regs[RAX] = n;
      t->info.state = READY;
      result = 0;
    }
    break;
  }
  unlock(flags);
  return result;
}
// A privileged interrupt gives a specific process up to one timer slice.
// Service processes only execute in these bounded turns on the boot CPU.
void process_dispatch(uint32_t pid) {
  __asm__ volatile("int $49" ::"D"((uint64_t)pid) : "memory", "cc");
}
static uint64_t *resume_kernel(struct cpu *cpu, uint64_t *frame) {
  struct task *t = cpu->current;
  save_ext(&t->ext);
  load_ext(&cpu->ext);
  memcpy(t->regs, frame, sizeof(t->regs));
  switch_root(kernel_root);
  cpu->current = NULL;
  t->running = 0;
  if (t->app)
    t->info.state = REQUEST;
  if (t->cancel)
    terminate(t, KILLED, 137);
  return cpu->kernel_frame;
}
uint64_t *process_tick(uint64_t *frame) {
  unsigned id = cpu_index();
  struct cpu *cpu = &cpus[id];
  unsigned wanted = frame[VECTOR] == 49 ? frame[RDI] : 0;
  uint64_t flags = lock();
  if (cpu->current) {
    user_ticks++;
    cpu->ticks++;
    cpu->current->info.preemptions++;
    frame = resume_kernel(cpu, frame);
    if (!id)
      goto done;
  }
  struct task *lane = &lanes[id];
  if (lane->info.state == READY && !lane->running &&
      (id || (wanted && lane->info.pid == wanted))) {
    cpu->kernel_frame = frame;
    cpu->current = lane;
    lane->running = 1;
    save_ext(&cpu->ext);
    switch_root((void *)lane->root);
    load_ext(&lane->ext);
    frame = lane->regs;
    goto done;
  }
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct task *t = &tasks[wanted ? i : cursor];
    if (!wanted)
      cursor = (cursor + 1) % PROCESS_LIMIT;
    if (t->app && !wanted)
      continue;
    if (t->info.state == SLEEPING && timer_ticks >= t->wake)
      t->info.state = READY;
    if (t->info.state != READY || t->running ||
        (wanted ? t->info.pid != wanted : t->info.service))
      continue;
    cpu->kernel_frame = frame;
    cpu->current = t;
    t->running = 1;
    t->info.cpus |= 1U << id;
    t->info.slices++;
    save_ext(&cpu->ext);
    switch_root((void *)t->root);
    load_ext(&t->ext);
    frame = t->regs;
    break;
  }
done:
  unlock(flags);
  return frame;
}

// The current user CR3 covers the fixed image and the committed heap.
// Validate the entire copy, including the guard and uncommitted tail.
static long write_output(struct task *t, uint64_t ptr, uint64_t n) {
  if (n > 1024)
    return -22;
  if (!n)
    return 0;
  uint64_t off = ptr - USER_BASE;
  if (off > USER_END + t->chunks * HEAP_CHUNK - n ||
      (off < USER_GUARD + PAGE && off + n > USER_GUARD))
    return -14;
  size_t room = OUTPUT_SIZE - t->info.length;
  size_t copy = n < room ? n : room;
  // SYS_WRITE still runs on the validated caller mapping, including shared
  // code.
  memcpy(t->output + t->info.length, (void *)ptr, copy);
  t->info.length += copy;
  if (t->info.dropped <= UINT32_MAX - (n - copy))
    t->info.dropped += n - copy;
  return n;
}
static uint64_t *trap(struct cpu *cpu, uint64_t *frame) {
  struct task *t = cpu->current;
  if (!t)
    panic("user trap without process");
  if (t->cancel)
    return resume_kernel(cpu, frame);
  unsigned vector = frame[VECTOR];
  if (vector == 129 && t->app)
    return resume_kernel(cpu, frame);
  if (vector != 128 || t->app) {
    t->info.rip = frame[RIP];
    t->info.error = frame[ERROR];
    if (vector == 14)
      __asm__ volatile("mov %%cr2,%0" : "=r"(t->info.fault_at));
    uint64_t *resume = resume_kernel(cpu, frame);
    if (t->app == 2) {
      t->info.state = FAULTED;
      t->info.status = 128 + vector;
    } else
      terminate(t, FAULTED, 128 + vector);
    return resume;
  }
  uint64_t a = frame[RDI];
  long result = -38;
  switch (frame[RAX]) {
  case SYS_EXIT: {
    uint64_t *resume = resume_kernel(cpu, frame);
    terminate(t, EXITED, a & 255);
    return resume;
  }
  case SYS_WRITE:
    result = write_output(t, a, frame[RSI]);
    break;
  case SYS_CPU:
    result = cpu - cpus;
    break;
  case SYS_CALL: {
    uint64_t off = a - USER_BASE;
    result = -14;
    // The entire reply capacity must lie in one private writable span.
    if (frame[RSI] > MESSAGE_SIZE ||
        !((off >= USER_DATA && off <= USER_GUARD - MESSAGE_SIZE) ||
          (off >= USER_GUARD + PAGE && off <= USER_SOURCE - MESSAGE_SIZE)))
      break;
    t->message = (char *)(t->root + TABLES * PAGE + (off - USER_DATA));
    t->message_len = frame[RSI];
    t->info.state = REQUEST;
    return resume_kernel(cpu, frame);
  }
  case SYS_GROW: {
    // Only append a fresh run to this process. No caller-supplied address.
    if (t->chunks == HEAP_CHUNKS) {
      result = -12;
      break;
    }
    uint64_t page = alloc_pages(HEAP_CHUNK / PAGE);
    if (!page) {
      result = -12;
      break;
    }
    unsigned offset = USER_END + t->chunks * HEAP_CHUNK;
    t->extra[t->chunks++] = page;
    uint64_t *pt = (uint64_t *)(t->root + 3 * PAGE);
    for (unsigned i = 0; i < HEAP_CHUNK; i += PAGE)
      pt[(offset + i) / PAGE] = (page + i) | USER | PRESENT | WRITABLE | NX;
    switch_root((void *)t->root);
    result = USER_BASE + offset;
    break;
  }
  case SYS_TLS:
    if (a < USER_BASE + USER_DATA || a >= USER_BASE + USER_GUARD)
      result = -14;
    else {
      set_fs(a);
      result = 0;
    }
    break;
  case SYS_PID:
    result = t->info.pid;
    break;
  case SYS_EPOCH:
    result = boot_epoch();
    break;
  case SYS_TICKS:
    result = timer_ticks * 10;
    break;
  case SYS_LINE:
    t->info.state = INPUT;
    return resume_kernel(cpu, frame);
  case SYS_SLEEP:
    if (a > 86400000) {
      result = -22;
      break;
    }
    frame[RAX] = 0;
    t->wake = timer_ticks + (a + 9) / 10;
    t->info.state = SLEEPING;
    return resume_kernel(cpu, frame);
  }
  frame[RAX] = result;
  return frame;
}

uint64_t *process_trap(uint64_t *frame) {
  uint64_t flags = lock();
  uint64_t *next = trap(&cpus[cpu_index()], frame);
  unlock(flags);
  return next;
}

// ELF applications are dispatched only by the boot CPU broker. Between
// turns they cannot run, so user memory stays stable during a copy.
static struct task *blocked_app(unsigned pid) {
  for (unsigned i = 0; i < PROCESS_LIMIT; i++)
    if (tasks[i].app && tasks[i].info.pid == pid &&
        tasks[i].info.state == REQUEST)
      return &tasks[i];
  return NULL;
}
int app_new(const char *name, int init) {
  if (init && blocked_app(1))
    return -16;
  if (!enabled || !boot->pack_size)
    return -95;
  if (next_pid > 0x7fffffff)
    return -11;
  struct task *t = NULL;
  uint64_t flags = lock();
  for (unsigned i = 0; i < PROCESS_LIMIT; i++)
    if (tasks[i].info.state == FREE) {
      t = &tasks[i];
      memset(t, 0, sizeof(*t));
      break;
    }
  unlock(flags);
  if (!t)
    return -11;
  t->root = alloc_pages(APP_PAGES);
  if (!t->root)
    return -12;
  uint64_t *root = (void *)t->root, *pdp = root + 512;
  memcpy(root, kernel_root, PAGE);
  root[USER_BASE >> 39] = (uintptr_t)pdp | 7;
  size_t len = strlen(name);
  if (len >= sizeof(t->info.name))
    len = sizeof(t->info.name) - 1;
  memcpy(t->info.name, name, len);
  flags = lock();
  t->app = 1;
  t->info.pid = init ? 1 : next_pid++;
  t->info.state = REQUEST;
  unlock(flags);
  return t->info.pid;
}
// The broker reserves sixteen separate 8 MiB slots. Never expose a physical
// address in the user ABI. Only the broker can install or release a slot.
static struct {
  uint64_t addr;
  size_t pages;
} shared[SHM_SLOTS];

long app_shared(unsigned pid, unsigned slot, size_t bytes, unsigned prot) {
  if (slot >= SHM_SLOTS || bytes > SHM_BYTES)
    return -22;
  size_t pages = (bytes + PAGE - 1) / PAGE;
  if (!pid) {
    if (!bytes) {
      if (shared[slot].addr)
        release_pages(shared[slot].addr, shared[slot].pages);
      shared[slot].addr = shared[slot].pages = 0;
      return 0;
    }
    if (shared[slot].addr)
      return -17;
    shared[slot].addr = alloc_pages(pages);
    shared[slot].pages = pages;
    return shared[slot].addr ? 0 : -12;
  }
  struct task *t = blocked_app(pid);
  if (!t || !shared[slot].addr || pages > shared[slot].pages)
    return -22;
  // Populate all required tables before installing the first shared PTE.
  uint64_t start = SHM_START + slot * SHM_BYTES;
  for (size_t i = 0; i < pages; i += 512)
    if (!leaf(t, start + i * PAGE, 1))
      return -12;
  for (size_t i = 0; i < shared[slot].pages; ++i) {
    uint64_t *pt = leaf(t, start + i * PAGE, 0);
    if (pt)
      pt[i & 511] = i < pages ? ((shared[slot].addr + i * PAGE) | PRESENT |
                                 USER | SYSV | NX | ((prot & 2) ? WRITABLE : 0))
                              : 0;
  }
  return 0;
}

// The inode owns one reference per page. PTEs hold independent references,
// so unlink, close and process exit can occur in any order.
#define FILE_SHARED 0x400
#define FILE_READONLY 0x800
long app_map_file(unsigned pid, uint64_t addr, size_t len, uint64_t *frames,
                  unsigned flags) {
  struct task *t = blocked_app(pid);
  uint64_t off = addr - USER_BASE;
  if (!t || off >= SHM_START || len > SHM_START - off || ((off | len) & 4095) ||
      ((flags & 4) && !(flags & 16)) || ((flags & 16) && (flags & 2)))
    return -22;
  if ((flags & 2) && !(flags & 8))
    return -13;
  for (size_t i = 0; i < len; i += PAGE)
    if (!leaf(t, off + i, 1))
      return -12;
  for (size_t i = 0; i < len; i += PAGE) {
    uint64_t *entry = leaf(t, off + i, 0) + (((off + i) >> 12) & 511);
    uint64_t phys = frames[i / PAGE];
    references[phys / PAGE]++;
    frame_drop(*entry);
    // The archive cache owns a reference, so granting write access to
    // a private read-only view later will first copy the page.
    if (flags & 16) {
      *entry = phys | USER | PRESENT | ((flags & 4) ? 0 : NX);
      continue;
    }
    *entry = phys | FILE_SHARED | ((flags & 8) ? 0 : FILE_READONLY) | NX |
             ((flags & 3) ? (PRESENT | USER) : 0) |
             ((flags & 2) ? WRITABLE : 0);
  }
  return 0;
}
void app_release_frame(uint64_t page) { frame_drop(page); }

// All user lanes are quiescent here. Writable mappings are copied at fork.
// Read-only pages are shared until a process grants write access via mprotect.
long app_space(unsigned pid, unsigned source) {
  struct task *dst = blocked_app(pid),
              *src = source ? blocked_app(source) : NULL;
  if (!dst || (source && !src) || dst == src)
    return -3;
  clear_space(dst);
  if (!src)
    return 0;
  uint64_t *pdp = (void *)(src->root + PAGE);
  for (unsigned g = 0; g < 512; g++) {
    uint64_t *pd = table(pdp + g, 0);
    if (!pd)
      continue;
    for (unsigned b = 0; b < 512; b++) {
      uint64_t *old = table(pd + b, 0);
      if (!old)
        continue;
      uint64_t *pt = leaf(dst, ((uint64_t)g << 30) + ((uint64_t)b << 21), 1);
      if (!pt)
        goto failed;
      for (unsigned j = 0; j < 512; j++) {
        uint64_t v = old[j], phys = v & ADDRESS;
        if (!phys)
          continue;
        if (!(v & SYSV)) {
          if ((v & WRITABLE) && !(v & FILE_SHARED)) {
            uint64_t copy = app_new_frame();
            if (!copy)
              goto failed;
            memcpy((void *)copy, (void *)phys, PAGE);
            v = (v & ~ADDRESS) | copy;
          } else
            references[phys / PAGE]++;
        }
        pt[j] = v;
      }
    }
  }
  return 0;
failed:
  clear_space(dst);
  return -12;
}

long app_memory(unsigned pid, uint64_t addr, void *data, size_t size, int op) {
  struct task *t = blocked_app(pid);
  uint64_t off = addr - USER_BASE;
  if (!t || off >= APP_SIZE || size > APP_SIZE - off)
    return -14;
  uint64_t end = off + size;
  if (op >= 0 || op == -4) {
    if (((off | size) & 4095) || op > 7 || (op >= 0 && (op & 6) == 6))
      return -22;
    if (off < SHM_START + SHM_BYTES * SHM_SLOTS && end > SHM_START)
      return -22;
    while (off < end) {
      uint64_t *pt = leaf(t, off, op > 0);
      uint64_t next = (off | 0x1fffffULL) + 1;
      if (!pt) {
        if (op > 0)
          return -12;
        off = next;
        continue;
      }
      for (; off < next && off < end; off += PAGE) {
        uint64_t *entry = pt + ((off >> 12) & 511);
        uint64_t phys = *entry & ADDRESS;
        if (op == -4) {
          frame_drop(*entry);
          *entry = 0;
        } else if (*entry & FILE_SHARED) {
          if ((op & 4) || ((op & 2) && (*entry & FILE_READONLY)))
            return -13;
          *entry = phys | (*entry & (FILE_SHARED | FILE_READONLY)) | NX |
                   (op ? (PRESENT | USER) : 0) | ((op & 2) ? WRITABLE : 0);
        } else if (!op) {
          *entry = phys; // PROT_NONE retains contents without a present PTE.
        } else {
          if (!phys) {
            phys = app_new_frame();
            if (!phys)
              return -12;
          } else if ((op & 2) && references[phys / PAGE] > 1) {
            uint64_t copy = app_new_frame();
            if (!copy)
              return -12;
            memcpy((void *)copy, (void *)phys, PAGE);
            frame_drop(*entry);
            phys = copy;
          }
          *entry = phys | USER | PRESENT | ((op & 2) ? WRITABLE : 0) |
                   ((op & 4) ? 0 : NX);
        }
      }
      if (op == -4) {
        unsigned j = 0;
        while (j < 512 && !pt[j])
          j++;
        if (j == 512) {
          uint64_t *pdp = (void *)(t->root + PAGE);
          uint64_t *pd = table(pdp + ((off - 1) >> 30), 0);
          pd[((off - 1) >> 21) & 511] = 0;
          release_pages((uintptr_t)pt, 1);
          j = 0;
          while (j < 512 && !pd[j])
            j++;
          if (j == 512) {
            pdp[(off - 1) >> 30] = 0;
            release_pages((uintptr_t)pd, 1);
          }
        }
      }
    }
    return 0;
  }
  // Validate the entire buffer before a copy can modify its destination.
  for (uint64_t i = off & ~4095ULL; i < end; i += PAGE) {
    uint64_t *pt = leaf(t, i, 0);
    uint64_t p = pt ? pt[(i >> 12) & 511] : 0;
    if (!(p & PRESENT) || (op != -1 && !(p & WRITABLE)))
      return -14;
  }
  while (size) {
    uint64_t *pt = leaf(t, off, 0);
    size_t pos = off & 4095, n = PAGE - pos;
    if (n > size)
      n = size;
    void *ptr = (void *)((pt[(off >> 12) & 511] & ADDRESS) + pos);
    if (op == -1)
      memcpy(data, ptr, n);
    else if (op == -2)
      memcpy(ptr, data, n);
    else
      memset(ptr, 0, n);
    if (data)
      data = (char *)data + n;
    off += n;
    size -= n;
  }
  return 0;
}
struct app_frame {
  uint64_t regs[WORDS];
  struct context_ext ext;
};
_Static_assert(sizeof(struct app_frame) == APP_CONTEXT, "thread frame");
long app_run(unsigned pid, void *context, unsigned count) {
  struct task *owner = blocked_app(pid);
  struct app_frame *frames = context;
  if (!owner)
    return -3;
  if (!count || count > cpu_count())
    return -22;
  for (unsigned i = 0; i < count; i++) {
    struct app_frame *f = &frames[i];
    if (f->regs[RIP] - USER_BASE >= APP_SIZE ||
        f->regs[RSP] - USER_BASE >= APP_SIZE ||
        (f->ext.fs && f->ext.fs - USER_BASE >= APP_SIZE))
      return -14;
  }
  uint64_t flags = lock();
  for (unsigned i = 0; i < count; i++) {
    struct task *lane = &lanes[i];
    struct app_frame *f = &frames[i];
    lane->app = 2;
    lane->root = owner->root;
    lane->info = (struct process_info){.pid = pid, .state = READY};
    memcpy(lane->regs, f->regs, sizeof(lane->regs));
    lane->regs[CS] = 0x2b;
    lane->regs[SS] = 0x33;
    lane->regs[FLAGS] = (lane->regs[FLAGS] & 0xcd5) | 0x202;
    lane->ext = f->ext;
    lane->ext.fp[27] = lane->ext.fp[26] = 0;
  }
  // A regular timer broadcast is also a fallback if the ICR is busy.
  if (count > 1 && !(local_apic[0x300 / 4] & 4096))
    local_apic[0x300 / 4] = 0xc0000 | 48;
  unlock(flags);
  process_dispatch(pid);
  for (;;) {
    flags = lock();
    unsigned pending = 0;
    for (unsigned i = 0; i < count; i++)
      pending += lanes[i].info.state == READY;
    if (!pending)
      break;
    unlock(flags);
    __asm__ volatile("pause");
  }
  unsigned fault = 0;
  for (unsigned i = 0; i < count; i++) {
    struct task *lane = &lanes[i];
    memcpy(frames[i].regs, lane->regs, sizeof(lane->regs));
    frames[i].ext = lane->ext;
    owner->info.slices++;
    owner->info.cpus |= 1u << i;
    owner->info.preemptions += lane->info.preemptions;
    if (lane->info.state == FAULTED) {
      owner->info.rip = lane->info.rip;
      owner->info.error = lane->info.error;
      owner->info.fault_at = lane->info.fault_at;
      fault = lane->info.status;
    }
    lane->info.state = FREE;
    lane->root = 0;
  }
  if (fault)
    terminate(owner, FAULTED, fault);
  unlock(flags);
  return fault ? -3 : frames[0].regs[VECTOR];
}
long app_complete(unsigned pid, long status, const char *data, size_t n) {
  struct task *t = blocked_app(pid);
  if (!t)
    return -3;
  uint64_t flags = lock();
  if (status == -2)
    t->info.length = t->info.dropped = 0;
  size_t room = OUTPUT_SIZE - t->info.length, copy = n < room ? n : room;
  if (copy)
    memcpy(t->output + t->info.length, data, copy);
  t->info.length += copy;
  t->info.dropped += n - copy;
  if (status >= 0)
    terminate(t, EXITED, status & 255);
  unlock(flags);
  return 0;
}
