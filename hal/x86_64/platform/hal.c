#include "hal.h"
#include "memory.h"
#include "process.h"
#include <string.h>
boot_info *boot;
volatile uint64_t timer_ticks;
uint64_t physical_total, physical_free, physical_initial;
static pmm_state physical;
static uint64_t pml4[512] __attribute__((aligned(4096)));
static uint64_t pdpt[512] __attribute__((aligned(4096)));
static uint64_t pd[36][512] __attribute__((aligned(4096)));
static uint64_t gdt[7] = {0, 0x00af9a000000ffffULL, 0x00cf92000000ffffULL, 0,
                          0, 0x00affa000000ffffULL, 0x00cff2000000ffffULL};
static struct __attribute__((packed)) {
  uint32_t reserved;
  uint64_t rsp[3];
  uint64_t rsv;
  uint64_t ist[7];
  uint64_t rsv2;
  uint16_t rsv3, iomap;
} tss;
static uint8_t fault_stack[32768] __attribute__((aligned(16)));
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
void serial_write(const char *s, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (s[i] == '\n') {
      while (!(in8(0x3fd) & 32)) {
      }
      out8(0x3f8, '\r');
    }
    while (!(in8(0x3fd) & 32)) {
    }
    out8(0x3f8, s[i]);
  }
}
static void text(const char *s) { serial_write(s, strlen(s)); }
static void hex(uint64_t n) {
  char s[19] = "0x0000000000000000";
  for (int i = 17; i >= 2; i--) {
    s[i] = "0123456789abcdef"[n & 15];
    n >>= 4;
  }
  text(s);
}
void panic(const char *s) {
  __asm__ volatile("cli");
  text("\nCRITICAL PANIC: ");
  text(s);
  text("\n");
  for (;;)
    __asm__ volatile("hlt");
}
uint64_t alloc_pages(size_t count) {
  uint64_t flags = irq_save();
  uint64_t p = pmm_allocate(&physical, count);
  physical_free = physical.available;
  irq_restore(flags);
  if (p)
    memset((void *)p, 0, count * 4096);
  return p;
}
// Only the scheduler releases its own complete allocations, with IRQs masked.
void release_pages(uint64_t addr, size_t pages) {
  if (pmm_release(&physical, addr, pages))
    panic("process page accounting");
  physical_free = physical.available;
}
unsigned input_depth(void) { return (kw - kr) & 1023; }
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
static void handle_interrupt(uint64_t *r) {
  uint64_t v = r[15];

  if (v == 255)
    return;
  if (v < 32) {
    uint64_t cr2;
    __asm__ volatile("mov %%cr2,%0" : "=r"(cr2));
    text("\nCPU EXCEPTION vector=");
    hex(v);
    text(" error=");
    hex(r[16]);
    text(" rip=");
    hex(r[17]);
    text(" cr2=");
    hex(cr2);
    panic("native exception");
  }
  if (v == 32)
    timer_ticks++;
  if (v == 44 || v == 33) {
    uint8_t status = in8(0x64);
    if (status & 1) {
      unsigned s = in8(0x60) | ((status & 32) ? 256 : 0);
      unsigned next = (kw + 1) & 1023;
      if (next != kr) {
        keys[kw] = s;
        kw = next;
      } else
        dropped++;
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
  irq_stats[v]++;
  if ((r[18] & 3) == 3 && (v == 128 || (v < 32 && v != 2 && v != 8 && v != 18)))
    return process_trap(r);
  handle_interrupt(
      r); // Complete device acknowledgement before switching stacks.
  return v == 32 ? process_tick(r) : r;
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
void hardware_init(void) {
  if (pmm_init(&physical, boot))
    panic("invalid memory map or reserved region overlap");
  physical_initial = physical_free = physical.available;
  physical_total = physical.total;
  pml4[0] = (uint64_t)pdpt | 3;
  for (unsigned j = 0; j < 4; j++) {
    pdpt[j] = (uint64_t)pd[j] | 3;
    for (unsigned i = 0; i < 512; i++)
      pd[j][i] = ((uint64_t)j * 512 + i) * 0x200000 | 0x83;
  }
  __asm__ volatile("mov %0,%%cr3" ::"r"(pml4) : "memory");
  uint64_t p = (uint64_t)&tss;
  tss.ist[0] = (uint64_t)fault_stack + sizeof(fault_stack);
  tss.iomap = sizeof(tss);
  tss.rsp[0] = process_init(pml4);
  gdt[3] = (sizeof(tss) - 1) | ((p & 0xffffff) << 16) | (0x89ULL << 40) |
           (((p >> 24) & 255) << 56);
  gdt[4] = p >> 32;
  struct __attribute__((packed)) {
    uint16_t size;
    uint64_t base;
  } gd = {sizeof(gdt) - 1, (uint64_t)gdt},
    it = {sizeof(idt) - 1, (uint64_t)idt};
  load_gdt(&gd);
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
  __asm__ volatile("lidt %0" ::"m"(it));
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
  wait_input();
  out8(0x64, 0xa8);
  wait_input();
  out8(0x64, 0xae);
  while (in8(0x64) & 1)
    in8(0x60);
  wait_input();
  out8(0x64, 0x20);
  unsigned limit = 100000;
  while (!(in8(0x64) & 1) && --limit) {
  }
  if (!limit)
    panic("PS/2 config timeout");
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
  __asm__ volatile("sti");
  text(
      "Physical memory initialized; own CR3, GDT, IDT; PIT and PS/2 enabled\n");
}
void kernel_entry(boot_info *b) {
  boot = b;
  text("PyKernel native entry\n");
  hardware_init();
  runtime_start();
}
