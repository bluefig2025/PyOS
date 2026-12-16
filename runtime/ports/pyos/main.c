#include "hal.h"
#include "py/builtin.h"
#include "py/compile.h"
#include "py/gc.h"
#include "py/mperrno.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stackctrl.h"
#include "shared/runtime/gchelper.h"
#include <string.h>
uint64_t gc_count, gc_ms, gc_max;
void gc_collect(void) {
  uint64_t start = timer_ticks;
  gc_collect_start();
  gc_helper_collect_regs_and_stack();
  gc_collect_end();
  uint64_t elapsed = (timer_ticks - start) * 10;
  gc_count++;
  gc_ms += elapsed;
  if (elapsed > gc_max)
    gc_max = elapsed;
}
mp_uint_t mp_hal_stdout_tx_strn(const char *s, size_t n) {
  serial_write(s, n);
  return n;
}
void mp_hal_stdout_tx_strn_cooked(const char *s, size_t n) {
  serial_write(s, n);
}
int mp_hal_stdin_rx_chr(void) {
  for (;;) {
    if (in8(0x3fd) & 1)
      return in8(0x3f8);
    __asm__ volatile("hlt");
  }
}
mp_uint_t mp_hal_ticks_ms(void) { return timer_ticks * 10; }
mp_uint_t mp_hal_ticks_us(void) { return timer_ticks * 10000; }
mp_uint_t mp_hal_ticks_cpu(void) {
  uint32_t a, d;
  __asm__ volatile("rdtsc" : "=a"(a), "=d"(d));
  return ((uint64_t)d << 32) | a;
}
void mp_hal_delay_ms(mp_uint_t ms) {
  uint64_t end = timer_ticks + (ms + 9) / 10;
  while (timer_ticks < end)
    __asm__ volatile("hlt");
}
void mp_hal_delay_us(mp_uint_t us) { mp_hal_delay_ms((us + 999) / 1000); }
void nlr_jump_fail(void *v) {
  (void)v;
  panic("uncaught native NLR");
}
void __assert_fail(const char *expr, const char *file, unsigned line,
                   const char *func) {
  (void)file;
  (void)line;
  (void)func;
  panic(expr);
}
MP_REGISTER_ROOT_POINTER(mp_obj_t vfs_read);
MP_REGISTER_ROOT_POINTER(mp_obj_t vfs_stat);
MP_REGISTER_ROOT_POINTER(mp_obj_t vfs_open);
mp_lexer_t *mp_lexer_new_from_file(qstr filename) {
  if (MP_STATE_PORT(vfs_read) == MP_OBJ_NULL)
    mp_raise_OSError(MP_ENOENT);
  mp_obj_t source =
      mp_call_function_1(MP_STATE_PORT(vfs_read), MP_OBJ_NEW_QSTR(filename));
  size_t len;
  const char *s = mp_obj_str_get_data(source, &len);
  char *copy = m_new(char, len + 1);
  memcpy(copy, s, len);
  copy[len] = 0;
  return mp_lexer_new_from_str_len(filename, copy, len, len + 1);
}
mp_import_stat_t mp_import_stat(const char *path) {
  if (MP_STATE_PORT(vfs_stat) == MP_OBJ_NULL)
    return MP_IMPORT_STAT_NO_EXIST;
  return mp_obj_get_int(mp_call_function_1(MP_STATE_PORT(vfs_stat),
                                           mp_obj_new_str(path, strlen(path))));
}
mp_obj_t mp_builtin_open(size_t n, const mp_obj_t *args, mp_map_t *kw) {
  if (MP_STATE_PORT(vfs_open) == MP_OBJ_NULL)
    mp_raise_OSError(MP_ENOENT);
  if (kw->used)
    mp_raise_TypeError(MP_ERROR_TEXT("open uses positional arguments"));
  return mp_call_function_n_kw(MP_STATE_PORT(vfs_open), n, 0, args);
}
MP_DEFINE_CONST_FUN_OBJ_KW(mp_builtin_open_obj, 1, mp_builtin_open);
// Keep a bounded tail for the framebuffer. Serial receives the complete
// exception as before, even when it is longer than the screen.
static char traceback[4096];
static size_t trace_length;
static void capture_trace(void *unused, const char *s, size_t n) {
  serial_write(s, n);
  if (n >= sizeof(traceback)) {
    s += n - sizeof(traceback);
    n = sizeof(traceback);
    trace_length = 0;
  } else if (n > sizeof(traceback) - trace_length) {
    size_t keep = sizeof(traceback) - n;
    memmove(traceback, traceback + trace_length - keep, keep);
    trace_length = keep;
  }
  memcpy(traceback + trace_length, s, n);
  trace_length += n;
}

void runtime_start(void) {
  mp_stack_ctrl_init();
  mp_stack_set_limit(boot->stack_size - 16384);
  gc_init((void *)boot->heap, (void *)(boot->heap + boot->heap_size));
  mp_init();
  serial_write("MicroPython initialized\n", 24);
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_obj_t mod = mp_import_name(qstr_from_str("kernel.main"), mp_const_none,
                                  MP_OBJ_NEW_SMALL_INT(0));
    (void)mod;
    nlr_pop();
  } else {
    const mp_print_t printer = {NULL, capture_trace};
    mp_obj_print_exception(&printer, MP_OBJ_FROM_PTR(nlr.ret_val));
    panic_python(traceback, trace_length);
  }
  mp_deinit();
  panic("kernel returned");
}
