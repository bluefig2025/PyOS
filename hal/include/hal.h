#pragma once
unsigned long boot_epoch(void);
#include "boot.h"
extern boot_info *boot;
extern volatile uint64_t timer_ticks;
const char *timer_probe(void);
int start_local_timer(void);
extern uint64_t physical_total, physical_free, physical_initial;
static inline void out8(uint16_t p, uint8_t v) {
  __asm__ volatile("outb %0,%1" ::"a"(v), "Nd"(p));
}
static inline uint8_t in8(uint16_t p) {
  uint8_t v;
  __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(p));
  return v;
}
void serial_write(const char *, size_t);
void panic(const char *) __attribute__((noreturn));
void panic_exception(const uint64_t *frame) __attribute__((noreturn));
void panic_python(const char *trace, size_t size) __attribute__((noreturn));
void panic_stop_peers(void);
void panic_allow_restart(void);
void panic_manual(void) __attribute__((noreturn));
int restart_available(void);
int recovery_key(void);
void kernel_restart(void) __attribute__((noreturn));
void panic_halt(void) __attribute__((noreturn));
void hardware_init(void);
uint64_t alloc_pages(size_t);
int keyboard_read(void);
int input_read(void);
void input_push(unsigned);
unsigned input_depth(void);
extern int mouse_ready;
uint64_t keyboard_dropped(void);
void runtime_start(void) __attribute__((noreturn));
extern volatile uint64_t irq_stats[256];
extern volatile uint32_t *local_apic;
int map_io(uint64_t, size_t);

static inline uint64_t irq_save(void) {
  uint64_t flags;
  __asm__ volatile("pushfq; popq %0; cli" : "=r"(flags)::"memory");
  return flags;
}
static inline void irq_restore(uint64_t flags) {
  if (flags & 512)
    __asm__ volatile("sti" ::: "memory");
}
void release_pages(uint64_t addr, size_t pages);
