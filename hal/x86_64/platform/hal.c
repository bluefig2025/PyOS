#include "hal.h"
#include "memory.h"
#include "process.h"
#include "version.h"
#include <cpuid.h>
#include <string.h>
boot_info *boot;
// UTC seconds at boot. Firmware time may be absent on some platforms.
unsigned long boot_epoch(void) {
  static const int offsets[] = {0,   31,  59,  90,  120, 151,
                                181, 212, 243, 273, 304, 334};
  long y = boot->year, m = boot->month;
  if (y < 1970 || m < 1 || m > 12 || boot->day < 1)
    return 0;
  long prev = y - 1;
  long days = 365 * (y - 1970) + (prev / 4 - prev / 100 + prev / 400) - 477;
  days += offsets[m - 1] + boot->day - 1;
  if (m > 2 && y % 4 == 0 && (y % 100 != 0 || y % 400 == 0))
    days++;
  return ((days * 24 + boot->hour) * 60 + boot->minute) * 60 + boot->second;
}

volatile uint64_t timer_ticks;
uint64_t physical_total, physical_free, physical_initial;
static pmm_state physical;
static uint64_t pml4[512] __attribute__((aligned(4096)));
static uint64_t pdpt[512] __attribute__((aligned(4096)));
static uint64_t pd[36][512] __attribute__((aligned(4096)));
static uint64_t template[7] = {
    0, 0x00af9a000000ffffULL, 0x00cf92000000ffffULL, 0,
    0, 0x00affa000000ffffULL, 0x00cff2000000ffffULL};
static struct __attribute__((packed)) {
  uint32_t reserved;
  uint64_t rsp[3];
  uint64_t rsv;
  uint64_t ist[7];
  uint64_t rsv2;
  uint16_t rsv3, iomap;
} tss[CPU_LIMIT];
static uint64_t gdt[CPU_LIMIT][7];
static uint8_t ap_stacks[CPU_LIMIT][16384] __attribute__((aligned(16)));
static uint8_t trap_stacks[CPU_LIMIT][32768] __attribute__((aligned(16)));
static uint8_t fault_stack[CPU_LIMIT][32768] __attribute__((aligned(16)));
typedef struct __attribute__((packed)) {
  uint16_t low, selector;
  uint8_t ist, type;
  uint16_t mid;
  uint32_t high, zero;
} gate;
static gate idt[256];
extern void *isr_table[];
extern void isr39(void), isr44(void), isr47(void), load_gdt(void *);
static volatile uint16_t keys[1024];
static volatile unsigned kr, kw;
static volatile uint64_t dropped;
int mouse_ready;
static int uart_ready(void) {
  for (unsigned i = 0; i < 100000; i++) {
    uint8_t status = in8(0x3fd);
    if (status == 255)
      break;
    if (status & 32)
      return 1;
  }
  return 0;
}
void serial_write(const char *s, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (!uart_ready())
      return;
    if (s[i] == '\n') {
      out8(0x3f8, '\r');
      if (!uart_ready())
        return;
    }
    out8(0x3f8, s[i]);
  }
}
static void text(const char *s) { serial_write(s, strlen(s)); }
static unsigned char pmm_lock;
static void lock_pmm(void) {
  while (__atomic_test_and_set(&pmm_lock, __ATOMIC_ACQUIRE))
    __asm__ volatile("pause");
}
static void unlock_pmm(void) { __atomic_clear(&pmm_lock, __ATOMIC_RELEASE); }
uint64_t alloc_pages(size_t count) {
  uint64_t flags = irq_save();
  lock_pmm();
  uint64_t p = pmm_allocate(&physical, count);
  physical_free = physical.available;
  unlock_pmm();
  irq_restore(flags);
  if (p)
    memset((void *)p, 0, count * 4096);
  return p;
}
// Only the scheduler releases its own complete allocations, with IRQs masked.
void release_pages(uint64_t addr, size_t pages) {
  lock_pmm();
  if (pmm_release(&physical, addr, pages))
    panic("process page accounting");
  physical_free = physical.available;
  unlock_pmm();
}
unsigned input_depth(void) { return (kw - kr) & 1023; }
void input_push(unsigned s) {
  uint64_t flags = irq_save();
  unsigned next = (kw + 1) & 1023;
  if (next != kr) {
    keys[kw] = s;
    kw = next;
  } else
    dropped++;
  irq_restore(flags);
}
int input_read(void) {
  __asm__ volatile("cli");
  int c = -1;
  if (kr != kw) {
    c = keys[kr];
    kr = (kr + 1) & 1023;
  }
  __asm__ volatile("sti");
  return c;
}
int keyboard_read(void) {
  int c;
  do {
    c = input_read();
  } while (c > 255);
  return c;
}
uint64_t keyboard_dropped(void) { return dropped; }
volatile uint64_t irq_stats[256];
volatile uint32_t *local_apic;
enum { PIT_CLOCK, LAPIC_CLOCK, X2_CLOCK };
static unsigned clock_mode;
static void msr_write(unsigned index, uint64_t v);
static int timer_vector(uint64_t v) {
  return v == (clock_mode == PIT_CLOCK ? 32 : 51);
}
static uint64_t high[128][512] __attribute__((aligned(4096)));
int map_io(uint64_t start, size_t size) {
  static unsigned allocated = 4;
  for (uint64_t p = start & ~0x1fffffULL; p < start + size; p += 0x200000) {
    unsigned top = p >> 39, i = (p >> 30) & 511, j = (p >> 21) & 511;
    if (top >= 128)
      return 0;
    uint64_t *table = top ? high[top] : pdpt;
    if (top)
      pml4[top] = (uintptr_t)table | 3;
    if (!table[i]) {
      if (allocated == 36)
        return 0;
      table[i] = (uintptr_t)pd[allocated++] | 3;
    }
    uint64_t *leaf = (void *)(table[i] & ~4095ULL);
    leaf[j] = p | 0x9b;
    __asm__ volatile("invlpg (%0)" ::"r"(p) : "memory");
  }
  return 1;
}
// A stopped CPU must release its user address space before the bootstrap
// processor can recycle any pages. These flags live in the retained HAL.
static unsigned parked;
static volatile int recovery_wait;
static void handle_interrupt(uint64_t *r) {
  uint64_t v = r[15];

  if (v == 255)
    return;
  if (v < 32)
    panic_exception(r);
  if (timer_vector(v) && !recovery_wait)
    timer_ticks++;
  if (clock_mode == X2_CLOCK) {
    msr_write(0x80b, 0); // x2APIC EOI
    return;
  }
  if (v == 44 || v == 33) {
    uint8_t status = in8(0x64);
    if (status & 1) {
      unsigned s = in8(0x60) | ((status & 32) ? 256 : 0);
      input_push(s);
    }
    if (!local_apic && v == 44)
      out8(0xa0, 0x20);
  }
  if (local_apic) {
    local_apic[0xb0 / 4] = 0;
    return;
  }
  if (v == 39) {
    out8(0x20, 0x0b);
    if (!(in8(0x20) & 0x80))
      return;
  }
  if (v == 47) {
    out8(0xa0, 0x0b);
    if (!(in8(0xa0) & 0x80)) {
      out8(0x20, 0x20);
      return;
    }
    out8(0xa0, 0x20);
  }
  out8(0x20, 0x20);
}
uint64_t *interrupt_dispatch(uint64_t *r) {
  uint64_t v = r[15];
  __atomic_add_fetch(&irq_stats[v], 1, __ATOMIC_RELAXED);
  if (v == 50) {
    local_apic[0xb0 / 4] = 0;
    __asm__ volatile("mov %0,%%cr3" ::"r"(pml4) : "memory");
    __atomic_fetch_or(&parked, 1u << cpu_index(), __ATOMIC_RELEASE);
    panic_halt();
  }
  // While waiting for an explicit decision, acknowledge interrupts but
  // never enter the scheduler, dispatch user traps or wake stopped peers.
  if (recovery_wait) {
    handle_interrupt(r);
    return r;
  }
  if (v == 49)
    return process_tick(r);
  if (v == 48) {
    local_apic[0xb0 / 4] = 0;
    return process_tick(r);
  }
  if ((r[18] & 3) == 3 &&
      (v == 128 || v == 129 || (v < 32 && v != 2 && v != 8 && v != 18)))
    return process_trap(r);
  handle_interrupt(
      r); // Complete device acknowledgement before switching stacks.
  // Only the selected BSP timer advances time and schedules other cores.
  if (timer_vector(v) && cpu_count() > 1 && !(local_apic[0x300 / 4] & 4096))
    local_apic[0x300 / 4] = 0xc0000 | 48;
  return timer_vector(v) ? process_tick(r) : r;
}
static void set_gate(unsigned n, void *fn) {
  uint64_t p = (uint64_t)fn;
  idt[n] =
      (gate){p & 65535, 8, n == 8 ? 1 : 0, 0x8e, (p >> 16) & 65535, p >> 32, 0};
}
static void wait_input(void) {
  for (unsigned i = 0; i < 100000; i++)
    if (!(in8(0x64) & 2))
      return;
  panic("PS/2 input timeout");
}
static int aux_command(uint8_t command) {
  for (int retry = 0; retry < 3; retry++) {
    wait_input();
    out8(0x64, 0xd4);
    wait_input();
    out8(0x60, command);
    for (unsigned j = 0; j < 100000; j++) {
      uint8_t status = in8(0x64);
      if (!(status & 1))
        continue;
      uint8_t response = in8(0x60);
      if (!(status & 32))
        continue;
      if (response == 0xfa)
        return 1;
      if (response == 0xfe)
        break;
    }
  }
  return 0;
}
struct __attribute__((packed)) desc_ptr {
  uint16_t size;
  uint64_t base;
};
static void load_idt(void) {
  struct desc_ptr it = {sizeof(idt) - 1, (uintptr_t)idt};
  __asm__ volatile("lidt %0" ::"m"(it));
}
extern void app_syscall(void);
static struct {
  uint64_t stack, user_sp;
} gates[CPU_LIMIT];
static void msr_write(unsigned index, uint64_t v) {
  __asm__ volatile("wrmsr" ::"c"(index), "a"((uint32_t)v),
                   "d"((uint32_t)(v >> 32))
                   : "memory");
}
static uint64_t read_tsc(void) {
  uint32_t a, d;
  __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d) :: "memory");
  return ((uint64_t)d << 32) | a;
}

static uint32_t tick_reference(void) {
  unsigned a, b, c, d;
  // Intel's architectural TSC/crystal ratio, if all three fields are valid.
  if (__get_cpuid_max(0, NULL) >= 0x15) {
    __cpuid_count(0x15, 0, a, b, c, d);
    if (a && b && c) {
      uint64_t cycles = (uint64_t)c * b / a / 100;
      if (cycles >= 100000 && cycles <= 100000000)
        return cycles;
    }
  }
  return boot->tsc_10ms;
}

const char *timer_probe(void) {
  // Never HLT until two interrupts arrive. The iteration limit also bounds
  // the test on a machine with a stuck or misreported time counter.
  uint64_t before = timer_ticks, interval = tick_reference();
  uint64_t timeout = interval ? interval * 10 : 300000000;
  uint64_t start = read_tsc();
  for (unsigned i = 0; i < 10000000 && read_tsc() - start < timeout; ++i) {
    if (timer_ticks - before >= 2)
      return clock_mode == PIT_CLOCK ? "PIT" :
             clock_mode == X2_CLOCK ? "x2APIC" : "LAPIC";
    __asm__ volatile("pause");
  }
  return NULL;
}

static void timer_write(unsigned reg, uint32_t value) {
  if (clock_mode == X2_CLOCK)
    msr_write(0x800 + reg / 16, value);
  else
    local_apic[reg / 4] = value;
}

int start_local_timer(void) {
  unsigned a, b, c, d, low, high;
  uint32_t interval = tick_reference();
  __cpuid(1, a, b, c, d);
  if (!interval || !(d & (1u << 9)) || cpu_count() != 1 || clock_mode)
    return 0;
  __asm__ volatile("rdmsr" : "=a"(low), "=d"(high) : "c"(0x1b));
  if (!(low & (1u << 11)))
    return 0;
  int x2 = low & (1u << 10);
  if (!x2 && (high || (low & 0xfffff000) != 0xfee00000 ||
              !map_io(0xfee00000, 4096)))
    return 0;
  uint64_t flags = irq_save();
  out8(0x21, 255);
  out8(0xa1, 255);
  if (!x2)
    local_apic = (void *)0xfee00000UL;
  clock_mode = x2 ? X2_CLOCK : LAPIC_CLOCK;
  timer_write(0x80, 0);         // accept all interrupt priorities
  timer_write(0x350, 1 << 16); // mask legacy ExtINT
  timer_write(0xf0, 0x1ff);    // software enable, spurious vector 255
  timer_write(0x320, (1 << 16) | 51);
  timer_write(0x3e0, 3);        // divide by 16
  timer_write(0x380, 0xffffffff);
  uint64_t start = read_tsc(), elapsed = 0;
  for (unsigned i = 0; i < 10000000; ++i) {
    elapsed = read_tsc() - start;
    if (elapsed >= interval)
      break;
    __asm__ volatile("pause");
  }
  uint32_t current;
  if (x2)
    __asm__ volatile("rdmsr" : "=a"(current), "=d"(high) : "c"(0x839));
  else
    current = local_apic[0x390 / 4];
  timer_write(0x380, 0);
  int ok = elapsed >= interval && elapsed <= (uint64_t)interval * 10 && current;
  if (ok) {
    uint32_t count = (uint64_t)(0xffffffffu - current) * interval / elapsed;
    ok = count >= 100;
    if (ok) {
      timer_write(0x320, (1 << 17) | 51); // periodic, 100 Hz
      timer_write(0x380, count);
    }
  }
  irq_restore(flags);
  return ok;
}
static void cpu_tables(unsigned i, uintptr_t stack) {
  uint64_t p = (uintptr_t)&tss[i];
  tss[i].ist[0] = (uintptr_t)&fault_stack[i][sizeof(fault_stack[i])];
  tss[i].iomap = sizeof(tss[i]);
  tss[i].rsp[0] = stack;
  memcpy(gdt[i], template, sizeof(template));
  gdt[i][3] = (sizeof(tss[i]) - 1) | ((p & 0xffffff) << 16) | (0x89ULL << 40) |
              (((p >> 24) & 255) << 56);
  gdt[i][4] = p >> 32;
  struct desc_ptr gd = {sizeof(template) - 1, (uintptr_t)gdt[i]};
  load_gdt(&gd);
  gates[i].stack = stack;
  msr_write(0xc0000102, (uintptr_t)&gates[i]);
  msr_write(0xc0000081, 8ULL << 32);
  msr_write(0xc0000082, (uintptr_t)app_syscall);
  msr_write(0xc0000084, 0x47700); // mask TF, IF, DF, IOPL, NT and AC
  unsigned lo, hi;
  __asm__ volatile("rdmsr" : "=a"(lo), "=d"(hi) : "c"(0xc0000080));
  msr_write(0xc0000080, ((uint64_t)hi << 32) | lo | 1);
}
static unsigned online = 1;
static uint8_t cpu_map[256];
static int startup_failed;
unsigned cpu_count(void) { return __atomic_load_n(&online, __ATOMIC_ACQUIRE); }
unsigned cpu_index(void) {
  return local_apic ? cpu_map[local_apic[0x20 / 4] >> 24] : 0;
}
void ap_main(void) {
  unsigned i = cpu_index();
  cpu_tables(i, (uintptr_t)&trap_stacks[i][sizeof(trap_stacks[i])]);
  load_idt();
  local_apic[0x80 / 4] = 0;
  local_apic[0x350 / 4] = local_apic[0x360 / 4] = 1 << 16;
  local_apic[0xf0 / 4] = 0x1ff;
  __atomic_store_n(&online, i + 1, __ATOMIC_RELEASE);
  for (;;)
    __asm__ volatile("sti; hlt" ::: "memory");
}
static int ipi(unsigned id, unsigned command) {
  for (unsigned i = 0; i < 100000; i++) {
    if (!(local_apic[0x300 / 4] & 4096)) {
      local_apic[0x310 / 4] = id << 24;
      local_apic[0x300 / 4] = command;
      return 1;
    }
    __asm__ volatile("pause");
  }
  return 0;
}
void panic_stop_peers(void) {
  if (local_apic && cpu_count() > 1)
    ipi(0, 0xc0000 | 50); // all excluding self
}

extern char ap_start[], ap_end[], ap_cr3[], ap_far[], ap_long[], ap_gdtr[],
    ap_stack[];
int cpu_start(unsigned id) {
  unsigned i = cpu_count();
  char *low = (void *)boot->trampoline;
  if (!local_apic || !low || i >= CPU_LIMIT || id >= 255 || startup_failed ||
      cpu_map[id] || id == (local_apic[0x20 / 4] >> 24) ||
      ap_end - ap_start > 4096)
    return 0;
  // APs start serially. Never reuse the page or stack after a timeout.
  cpu_map[id] = i;
  memcpy(low, ap_start, ap_end - ap_start);
  uint32_t base = (uintptr_t)template;
  memcpy(low + (ap_gdtr - ap_start) + 2, &base, 4);
  base = (uintptr_t)pml4;
  memcpy(low + (ap_cr3 - ap_start), &base, 4);
  base = (uintptr_t)low + (ap_long - ap_start);
  memcpy(low + (ap_far - ap_start), &base, 4);
  uintptr_t stack = (uintptr_t)&ap_stacks[i][sizeof(ap_stacks[i])];
  memcpy(low + (ap_stack - ap_start), &stack, 8);
  __asm__ volatile("mfence" ::: "memory");
  if (!ipi(id, 0x4500))
    goto fail;
  uint64_t start = timer_ticks;
  while (timer_ticks - start < 2)
    __asm__ volatile("hlt");
  for (int attempt = 0; attempt < 2; attempt++) {
    if (!ipi(id, 0x4600 | ((uintptr_t)low >> 12)))
      goto fail;
    start = timer_ticks;
    while (cpu_count() == i && timer_ticks - start < 10)
      __asm__ volatile("hlt");
    if (cpu_count() > i)
      return 1;
  }
fail:
  startup_failed = 1;
  return 0;
}
int restart_available(void) {
  uintptr_t root;
  __asm__ volatile("mov %%cr3,%0" : "=r"(root));
  if (cpu_index() || startup_failed || root != (uintptr_t)pml4 || pmm_lock)
    return 0;
  unsigned expected = (1u << cpu_count()) - 2;
  for (unsigned i = 0; i < 1000000; ++i) {
    if (__atomic_load_n(&parked, __ATOMIC_ACQUIRE) == expected) {
      kr = kw;
      // Discard bytes queued before the recovery prompt.
      for (unsigned j = 0; j < 256 && (in8(0x64) & 1); j++)
        in8(0x60);
      for (unsigned j = 0; j < 256 && (in8(0x3fd) & 1); j++)
        in8(0x3f8);
      recovery_wait = 1;
      return 1;
    }
    __asm__ volatile("pause");
  }
  return 0;
}

// Called with interrupts masked. The active timer wakes the BSP for COM1 too.
int recovery_key(void) {
  static const char restart[] = "restart", halt[] = "halt";
  char line[sizeof restart];
  unsigned n = 0;
  int pressed = 0;
  for (;;) {
    __asm__ volatile("sti; hlt; cli" ::: "memory");
    while (kr != kw) {
      unsigned code = keys[kr];
      kr = (kr + 1) & 1023;
      if (code == 1)
        return 0;
      if (code == 0x3f)
        pressed = 1;
      if (pressed && code == 0xbf)
        return 1;
    }
    while (in8(0x3fd) != 255 && (in8(0x3fd) & 1)) {
      char c = in8(0x3f8);
      if (c == '\r' || c == '\n') {
        if (n == sizeof restart - 1 && !memcmp(line, restart, n))
          return 1;
        if (n == sizeof halt - 1 && !memcmp(line, halt, n))
          return 0;
        n = 0;
      } else if (n < sizeof line)
        line[n++] = c;
    }
  }
}

extern char data_start[], data_end[], data_backup[], bss_start[], bss_end[];
void kernel_restart(void) {
  text("Warm kernel restart requested\n");
  // The stack is reserved by the loader, outside both reset regions.
  // Drop the entire panic call chain before entering the new kernel.
  extern void reenter_kernel(boot_info *, uintptr_t) __attribute__((noreturn));
  reenter_kernel(boot, boot->stack + boot->stack_size);
}

void hardware_init(void) {
  if (pmm_init(&physical, boot))
    panic("invalid memory map or reserved region overlap");
  physical_initial = physical_free = physical.available;
  physical_total = physical.total;
  if (recovery_wait) {
    // Keep the working interrupt routes and timebase. APs remain parked
    // until hardware discovery starts them again through INIT/SIPI.
    online = 1;
    parked = 0;
    memset(cpu_map, 0, sizeof(cpu_map));
    kr = kw = dropped = 0;
    cpu_tables(0, process_init(pml4));
    recovery_wait = 0;
    __asm__ volatile("sti" ::: "memory");
    text("Physical memory initialized; retained interrupt routes\n");
    return;
  }
  pml4[0] = (uint64_t)pdpt | 3;
  for (unsigned j = 0; j < 4; j++) {
    pdpt[j] = (uint64_t)pd[j] | 3;
    for (unsigned i = 0; i < 512; i++)
      pd[j][i] = ((uint64_t)j * 512 + i) * 0x200000 | 0x83;
  }
  __asm__ volatile("mov %0,%%cr3" ::"r"(pml4) : "memory");
  if (boot->framebuffer && boot->framebuffer + boot->framebuffer_size > 0x100000000ULL &&
      !map_io(boot->framebuffer, boot->framebuffer_size))
    boot->framebuffer = 0;
  cpu_tables(0, process_init(pml4));
  extern void isr48(void), isr49(void), isr50(void), isr51(void);
  set_gate(48, isr48);
  set_gate(49, isr49);
  set_gate(50, isr50);
  set_gate(51, isr51);
  for (unsigned i = 0; i < 34; i++)
    set_gate(i, isr_table[i]);
  extern void isr255(void), isr128(void);
  set_gate(128, isr128);
  idt[128].type = 0xee;
  extern void *msi_table[];
  for (unsigned i = 0; i < 8; i++)
    set_gate(i + 64, msi_table[i]);
  set_gate(255, isr255);
  set_gate(39, isr39);
  set_gate(44, isr44);
  set_gate(47, isr47);
  load_idt();
  out8(0x20, 0x11);
  out8(0xa0, 0x11);
  out8(0x21, 0x20);
  out8(0xa1, 0x28);
  out8(0x21, 4);
  out8(0xa1, 2);
  out8(0x21, 1);
  out8(0xa1, 1);
  out8(0x21, 0xfc);
  out8(0xa1, 0xff);
  out8(0x43, 0x36);
  unsigned divisor = 11932;
  out8(0x40, divisor & 255);
  out8(0x40, divisor >> 8);
  // USB-only systems can return 0xff for an absent i8042.
  if (in8(0x64) == 0xff)
    goto no_ps2;
  wait_input();
  out8(0x64, 0xa8);
  wait_input();
  out8(0x64, 0xae);
  for (unsigned i = 0; i < 256 && (in8(0x64) & 1); i++)
    in8(0x60);
  wait_input();
  out8(0x64, 0x20);
  unsigned limit = 100000;
  while (!(in8(0x64) & 1) && --limit) {
  }
  if (!limit)
    goto no_ps2;
  uint8_t cfg = in8(0x60);
  cfg = (cfg | 0x43) & ~0x30;
  wait_input();
  out8(0x64, 0x60);
  wait_input();
  out8(0x60, cfg);
  wait_input();
  out8(0x60, 0xf4);
  mouse_ready = aux_command(0xf6) && aux_command(0xf4);
  if (mouse_ready) {
    out8(0x21, 0xf8);
    out8(0xa1, 0xef);
  } else
    text("WARNING: PS/2 auxiliary ACK timeout\n");
  goto interrupts_ready;
no_ps2:
  out8(0x21, 0xfe);
  text("No PS/2 controller, waiting for USB input\n");
interrupts_ready:
  __asm__ volatile("sti");
  text(
      "Physical memory initialized; own CR3, GDT, IDT; PIT requested\n");
}
void kernel_entry(boot_info *b) {
  __asm__ volatile(
      "mov %%cr0,%%rax; and $-13,%%rax; or $2,%%rax; mov %%rax,%%cr0;"
      "mov %%cr4,%%rax; or $0x600,%%rax; mov %%rax,%%cr4; fninit" ::
          : "rax", "memory");
  if (recovery_wait) {
    memcpy(data_start, data_backup, data_end - data_start);
    memset(bss_start, 0, bss_end - bss_start);
    memset((void *)b->heap, 0, b->heap_size);
  } else {
    memcpy(data_backup, data_start, data_end - data_start);
  }
  boot = b;
  text("PyKernel native entry\n");
  hardware_init();
  runtime_start();
}
