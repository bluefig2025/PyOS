// Kernel-only fatal console. Never allocate, take a scheduler lock or call
// the window server here. The existing framebuffer is the background.
#include "hal.h"
#include "memory.h"
#include "panic_font.h"
#include "process.h"
#include "version.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

enum { WHITE = 0xf4f4f4, RED = 0xff8585, GOLD = 0xffcf70, CYAN = 0x8adfff };
static unsigned char panicking;
static int restart_armed;

void panic_allow_restart(void) { restart_armed = 1; }
static unsigned row, rows, column, columns;

void panic_halt(void) {
  for (;;)
    __asm__ volatile("cli; hlt" ::: "memory");
}

static void begin(void) {
  __asm__ volatile("cli" ::: "memory");
  if (__atomic_test_and_set(&panicking, __ATOMIC_ACQ_REL))
    panic_halt();
  panic_stop_peers();
  if (boot && framebuffer_bounds(boot, 0, 0, boot->width, boot->height)) {
    rows = boot->height / 16;
    columns = boot->width / 8;
  }
}

static void overlay(unsigned rgb, const char *s, size_t n) {
  if (!columns || !rows)
    return;
  if (!boot->pixel_format)
    rgb = (rgb >> 16) | (rgb & 0xff00) | ((rgb & 255) << 16);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (size_t k = 0; k < n && row < rows; k++) {
    unsigned ch = (unsigned char)s[k];
    if (ch == '\r')
      continue;
    if (ch == '\n' || column == columns) {
      row++;
      column = 0;
      if (ch == '\n' || row == rows)
        continue;
    }
    if (ch < 32 || ch > 126)
      ch = '?';
    // Only clear whole lines in text mode, where stale shell output
    // could run into the diagnostics. On the desktop paint one cell.
    if (boot->text_only == 1 && !column) {
      for (unsigned y = 0; y < 16; ++y)
        for (unsigned x = 0; x < boot->width; ++x)
          fb[(row * 16 + y) * boot->stride + x] = 0;
    }
    for (unsigned y = 0; y < 16; ++y) {
      unsigned bits = panic_font[ch * 8 + y / 2];
      size_t offset = (row * 16 + y) * boot->stride + column * 8;
      for (unsigned x = 0; x < 8; ++x)
        fb[offset + x] = (bits & (1u << x)) ? rgb : 0;
    }
    column++;
  }
}

static void report(unsigned color, const char *format, ...) {
  char line[256];
  va_list args;
  va_start(args, format);
  vsnprintf(line, sizeof(line), format, args);
  va_end(args);
  size_t n = strlen(line);
  serial_write(line, n);
  overlay(color, line, n);
}

// The index uses offsets from the running image, even after a warm restart.
extern const char kernel_base[];
struct symbol {
  uint32_t address, size, name;
};
extern const uint32_t panic_symbols[];

static const struct symbol *lookup(uint64_t pc) {
  pc -= (uintptr_t)kernel_base;
  const struct symbol *index = (const void *)(panic_symbols + 1);
  unsigned low = 0, high = panic_symbols[0];
  while (low < high) {
    unsigned mid = (low + high) / 2;
    if (index[mid].address <= pc)
      low = mid + 1;
    else
      high = mid;
  }
  if (!low || pc - index[low - 1].address >= index[low - 1].size)
    return NULL;
  return &index[low - 1];
}

static void trace(uint64_t pc, uint64_t fp, uint64_t sp, int interrupted) {
  const char *names = (const char *)(panic_symbols + 1) +
                      panic_symbols[0] * sizeof(struct symbol);
  report(CYAN, "Kernel call trace (most recent first):\n");
  // Only dereference increasing, aligned frame pointers on the supervisor
  // boot stack. Never follow pointers from a damaged stack or ring 3.
  uint64_t top = boot->stack + boot->stack_size;
  for (unsigned depth = 0; depth < 10; depth++) {
    const struct symbol *sym = lookup(interrupted ? pc : pc - 1);
    if (sym)
      report(WHITE, "  #%u  [<%016lx>] %s+0x%lx\n", depth, pc,
             names + sym->name, pc - (uintptr_t)kernel_base - sym->address);
    else {
      report(WHITE, "  #%u  [<%016lx>]\n", depth, pc);
      break;
    }
    if (sp < boot->stack || sp >= top || fp < sp || fp > top - 16 || (fp & 7))
      break;
    const uint64_t *frame = (const void *)fp;
    sp = fp + 16;
    pc = frame[1];
    fp = frame[0];
    interrupted = 0;
    if (!pc || !lookup(pc - 1))
      break;
  }
}

static __attribute__((noreturn)) void diagnose(const char *reason,
                                               const uint64_t *frame,
                                               const char *exception, size_t n,
                                               const uint64_t *caller) {
  uint64_t flags, cr2, cr3;
  __asm__ volatile("pushfq; popq %0; mov %%cr2,%1; mov %%cr3,%2"
                   : "=r"(flags), "=r"(cr2), "=r"(cr3)::"memory");
  begin();
  uint64_t pc = frame ? frame[17] : caller[1];
  uint64_t fp = frame ? frame[8] : caller[0];
  uint64_t sp = frame ? frame[20] : (uintptr_t)(caller + 2);
  serial_write("\n", 1);
  report(CYAN, "PyOS " PYOS_VERSION "  x86_64  /  kernel diagnostics\n");
  if (frame) {
    const char *kind = "Processor exception";
    switch (frame[15]) {
    case 0:
      kind = "Divide error (#DE)";
      break;
    case 6:
      kind = "Invalid opcode (#UD)";
      break;
    case 8:
      kind = "Double fault (#DF)";
      break;
    case 13:
      kind = "General protection fault (#GP)";
      break;
    case 14:
      kind = "Page fault (#PF)";
      break;
    }
    report(RED, "%s\n", kind);
    report(RED, "CPU EXCEPTION vector=0x%016lx error=0x%016lx\n", frame[15],
           frame[16]);
  }
  report(RED, "CRITICAL PANIC: %s\n", reason);
  report(WHITE,
         "CPU: %u   Online: %u   Uptime: %lu ms   Free memory: %lu KiB\n",
         cpu_index(), cpu_count(), timer_ticks * 10, physical_free / 1024);
  report(WHITE, "RIP: %016lx  RSP: %016lx  RBP: %016lx\n", pc, sp, fp);
  report(WHITE, "CR3: %016lx  RFLAGS: %016lx\n", cr3,
         frame ? frame[19] : flags);
  if (frame) {
    report(GOLD, "CR2: %016lx  CS: %04lx  SS: %04lx\n", cr2, frame[18],
           frame[21]);
    report(WHITE, "RAX: %016lx  RBX: %016lx  RCX: %016lx\n", frame[14],
           frame[13], frame[12]);
    report(WHITE, "RDX: %016lx  RSI: %016lx  RDI: %016lx\n", frame[11],
           frame[10], frame[9]);
    report(WHITE, "R8:  %016lx  R9:  %016lx  R10: %016lx\n", frame[7], frame[6],
           frame[5]);
    report(WHITE, "R11: %016lx  R12: %016lx  R13: %016lx\n", frame[4], frame[3],
           frame[2]);
    report(WHITE, "R14: %016lx  R15: %016lx\n", frame[1], frame[0]);
  }
  trace(pc, fp, sp, frame != NULL);
  int recover = restart_armed && !frame && (flags & 512) && restart_available();
  unsigned footer = recover ? 4 : 1;
  if (exception && rows > row + footer + 1 && columns) {
    // The full Python exception already went to COM1. Prefer the last lines
    // on a short display so the actual error and final halt line stay visible.
    size_t start = n;
    unsigned remaining = rows - row - footer - 1, chars = 0;
    while (start && remaining) {
      char ch = exception[--start];
      if (ch == '\n' || ++chars == columns) {
        remaining--;
        chars = 0;
      }
    }
    if (start)
      start++;
    overlay(GOLD, exception + start, n - start);
  }
  if (rows >= footer && row > rows - footer) {
    row = rows - footer;
    column = 0;
  }
  if (recover) {
    const char *keys = "[F5] Restart kernel in place    [Esc] Halt\n";
    const char *serial = "Serial: type restart or halt and press Enter.\n";
    const char *stopped = "Kernel stopped. Automatic restart is disabled.\n";
    report(GOLD, "Unsaved work and RAM files will be lost.\n");
    unsigned controls = row;
    report(CYAN, "%s", keys);
    report(WHITE, "%s", serial);
    report(RED, "%s", stopped);
    if (recovery_key())
      kernel_restart();
    // Black ink erases exactly the cells occupied by the old prompt.
    row = controls;
    overlay(0, keys, strlen(keys));
    overlay(0, serial, strlen(serial));
    overlay(0, stopped, strlen(stopped));
    row = controls;
  }
  report(RED, "System halted. Automatic restart is disabled.\n");
  panic_halt();
}

void panic_manual(void) {
  diagnose("Manual panic requested from PyShell", NULL, NULL, 0,
           __builtin_frame_address(0));
}

void panic(const char *s) {
  // Native invariants always take precedence over earlier preparation.
  restart_armed = 0;
  diagnose(s, NULL, NULL, 0, __builtin_frame_address(0));
}

void panic_exception(const uint64_t *frame) {
  diagnose("native exception", frame, NULL, 0, NULL);
}

void panic_python(const char *traceback, size_t size) {
  diagnose("Python kernel terminated", NULL, traceback, size,
           __builtin_frame_address(0));
}
