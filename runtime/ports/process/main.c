#include "process_abi.h"
#include "py/builtin.h"
#include "py/compile.h"
#include "py/gc.h"
#include "py/mperrno.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stackctrl.h"
#include "shared/runtime/gchelper.h"
#include "version.h"
#include <string.h>

static long call(long op, long a, long b) {
  __asm__ volatile("int $0x80" : "+a"(op) : "D"(a), "S"(b) : "memory", "cc");
  return op;
}
static __attribute__((noreturn)) void finish(int status) {
  call(SYS_EXIT, status, 0);
  __builtin_trap();
}
void gc_collect(void) {
  gc_collect_start();
  gc_helper_collect_regs_and_stack();
  gc_collect_end();
}
mp_uint_t mp_hal_stdout_tx_strn(const char *s, size_t n) {
  size_t done = 0;
  while (done < n) {
    long r =
        call(SYS_WRITE, (long)(s + done), n - done > 1024 ? 1024 : n - done);
    if (r <= 0)
      break;
    done += r;
  }
  return done;
}
void mp_hal_stdout_tx_strn_cooked(const char *s, size_t n) {
  mp_hal_stdout_tx_strn(s, n);
}
int mp_hal_stdin_rx_chr(void) { return -1; }
mp_uint_t mp_hal_ticks_ms(void) { return call(SYS_TICKS, 0, 0); }
mp_uint_t mp_hal_ticks_us(void) { return mp_hal_ticks_ms() * 1000; }
mp_uint_t mp_hal_ticks_cpu(void) { return mp_hal_ticks_ms(); }
void mp_hal_delay_ms(mp_uint_t ms) { call(SYS_SLEEP, ms, 0); }
void mp_hal_delay_us(mp_uint_t us) { mp_hal_delay_ms((us + 999) / 1000); }
void nlr_jump_fail(void *v) { finish(125); }
void __assert_fail(const char *e, const char *f, unsigned l, const char *fn) {
  finish(126);
}
mp_import_stat_t mp_import_stat(const char *path) {
  return MP_IMPORT_STAT_NO_EXIST;
}
mp_lexer_t *mp_lexer_new_from_file(qstr filename) {
  mp_raise_OSError(MP_EACCES);
}
mp_obj_t mp_builtin_open(size_t n, const mp_obj_t *args, mp_map_t *kw) {
  mp_raise_OSError(MP_EACCES);
}
MP_DEFINE_CONST_FUN_OBJ_KW(mp_builtin_open_obj, 1, mp_builtin_open);
static char message[MESSAGE_SIZE];
static mp_obj_t exchange(mp_obj_t data) {
  size_t n;
  const char *s = mp_obj_str_get_data(data, &n);
  if (n > sizeof(message))
    mp_raise_OSError(MP_EINVAL);
  memcpy(message, s, n);
  long r = call(SYS_CALL, (long)message, n);
  if (r < 0)
    mp_raise_OSError(-r);
  return mp_obj_new_bytes((const byte *)message, r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(exchange_obj, exchange);
static mp_obj_t cpu(void) { return mp_obj_new_int(call(SYS_CPU, 0, 0)); }
static MP_DEFINE_CONST_FUN_OBJ_0(cpu_obj, cpu);
static mp_obj_t pid(void) { return mp_obj_new_int(call(SYS_PID, 0, 0)); }
static MP_DEFINE_CONST_FUN_OBJ_0(pid_obj, pid);
static mp_obj_t ticks(void) {
  return mp_obj_new_int_from_ull(mp_hal_ticks_ms());
}
static MP_DEFINE_CONST_FUN_OBJ_0(ticks_obj, ticks);
static mp_obj_t sleep_ms(mp_obj_t ms) {
  if (call(SYS_SLEEP, mp_obj_get_int(ms), 0) < 0)
    mp_raise_ValueError(MP_ERROR_TEXT("sleep range"));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(sleep_obj, sleep_ms);
static mp_obj_t version(void) {
  return mp_obj_new_str(PYOS_VERSION, sizeof(PYOS_VERSION) - 1);
}
static MP_DEFINE_CONST_FUN_OBJ_0(version_obj, version);
static const byte *input;
static size_t remaining;
static mp_obj_t fd_read(mp_obj_t fd, mp_obj_t length) {
  mp_int_t n = mp_obj_get_int(length);
  if (mp_obj_get_int(fd) != 0)
    mp_raise_OSError(MP_EBADF);
  if (n < 0)
    mp_raise_OSError(MP_EINVAL);
  if ((size_t)n > remaining)
    n = remaining;
  mp_obj_t result = mp_obj_new_bytes(input, n);
  input += n;
  remaining -= n;
  return result;
}
static MP_DEFINE_CONST_FUN_OBJ_2(read_obj, fd_read);
static mp_obj_t fd_write(mp_obj_t fd, mp_obj_t data) {
  mp_int_t number = mp_obj_get_int(fd);
  if (number != 1 && number != 2)
    mp_raise_OSError(MP_EBADF);
  size_t n;
  const char *p = mp_obj_str_get_data(data, &n);
  return mp_obj_new_int_from_uint(mp_hal_stdout_tx_strn(p, n));
}
static MP_DEFINE_CONST_FUN_OBJ_2(write_obj, fd_write);
static const mp_rom_map_elem_t api[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_process)},
    {MP_ROM_QSTR(MP_QSTR_exchange), MP_ROM_PTR(&exchange_obj)},
    {MP_ROM_QSTR(MP_QSTR_cpu), MP_ROM_PTR(&cpu_obj)},
    {MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&read_obj)},
    {MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&write_obj)},
    {MP_ROM_QSTR(MP_QSTR_getpid), MP_ROM_PTR(&pid_obj)},
    {MP_ROM_QSTR(MP_QSTR_sleep_ms), MP_ROM_PTR(&sleep_obj)},
    {MP_ROM_QSTR(MP_QSTR_ticks_ms), MP_ROM_PTR(&ticks_obj)},
    {MP_ROM_QSTR(MP_QSTR_version), MP_ROM_PTR(&version_obj)},
};
static MP_DEFINE_CONST_DICT(user_globals, api);
const mp_obj_module_t process_module = {
    .base = {&mp_type_module}, .globals = (mp_obj_dict_t *)&user_globals};
MP_REGISTER_MODULE(MP_QSTR_process, process_module);
static const mp_rom_map_elem_t package[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_pyos)},
    {MP_ROM_QSTR(MP_QSTR_system), MP_ROM_PTR(&process_module)},
};
static MP_DEFINE_CONST_DICT(package_globals, package);
const mp_obj_module_t pyos_module = {
    .base = {&mp_type_module}, .globals = (mp_obj_dict_t *)&package_globals};
MP_REGISTER_MODULE(MP_QSTR_pyos, pyos_module);

// These checks execute at CPL3 in the same image as ordinary programs.
static void probe(unsigned kind) {
  unsigned short cs;
  __asm__ volatile("mov %%cs,%0" : "=r"(cs));
  if ((cs & 3) != 3)
    finish(99);
  static const char marker[] = "ring 3\n";
  call(SYS_WRITE, (long)marker, sizeof(marker) - 1);
  switch (kind) {
  case PROBE_READ:
    (void)*(volatile char *)0x4000000;
    break;
  case PROBE_WRITE:
    *(volatile char *)USER_BASE = 0;
    break;
  case PROBE_EXEC: {
    volatile unsigned char data[] = {0xc3};
    ((void (*)(void))data)();
    break;
  }
  case PROBE_GUARD:
    (void)*(volatile char *)(USER_BASE + USER_GUARD);
    break;
  case PROBE_COPY:
    if (call(SYS_WRITE, 0x4000000, 1) == -14 &&
        call(SYS_WRITE, USER_BASE + USER_GUARD - 1, 2) == -14 &&
        call(SYS_WRITE, -1, 8) == -14 &&
        call(SYS_WRITE, USER_BASE + USER_END - 1, 2) == -14 &&
        call(SYS_CALL, USER_BASE, 1) == -14 &&
        call(SYS_CALL, USER_BASE + USER_GUARD - 10, 1) == -14 &&
        call(SYS_CALL, USER_BASE + USER_SOURCE, 1) == -14 &&
        call(SYS_CALL, (long)message, MESSAGE_SIZE + 1) == -14 &&
        call(999, 0, 0) == -38)
      finish(0);
    break;
  case PROBE_LOOP:
    for (;;)
      __asm__ volatile("pause");
  }
  finish(97);
}
static void eval_source(const char *src, size_t len, qstr name,
                        bool interactive) {
  mp_lexer_t *lexer = mp_lexer_new_from_str_len(name, src, len, 0);
  mp_parse_tree_t tree = mp_parse(lexer, interactive ? MP_PARSE_SINGLE_INPUT
                                                     : MP_PARSE_FILE_INPUT);
  mp_obj_t fn = mp_compile(&tree, name, interactive);
  mp_call_function_0(fn);
}
static void exception(mp_obj_t err) {
  if (mp_obj_exception_match(err, MP_OBJ_FROM_PTR(&mp_type_SystemExit))) {
    mp_obj_t value = mp_obj_exception_get_value(err);
    finish(value == mp_const_none ? 0
           : mp_obj_is_int(value) ? mp_obj_get_int_truncated(value)
                                  : 1);
  }
  mp_obj_print_exception(&mp_plat_print, err);
}
static void repl(const char *src, qstr name) {
  for (;;) {
    size_t len = call(SYS_LINE, 0, 0);
    if (!len)
      finish(0);
    nlr_buf_t line;
    if (nlr_push(&line) == 0) {
      eval_source(src, len, name, true);
      nlr_pop();
    } else
      exception(MP_OBJ_FROM_PTR(line.ret_val));
  }
}
extern unsigned char heap_start[];
__attribute__((noreturn)) void user_start(size_t len, unsigned kind,
                                          size_t arglen, size_t inlen) {
  if (kind && kind != REPL && kind != SERVICE)
    probe(kind);
  const char *src = (void *)(USER_BASE + USER_SOURCE);
  mp_stack_ctrl_init();
  mp_stack_set_limit(224 * 1024);
  gc_init(heap_start, (void *)(USER_BASE + USER_GUARD));
  mp_init();
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_obj_t argv = mp_obj_new_list(0, NULL);
    const char *args = src + len;
    for (size_t off = 0; off < arglen;) {
      size_t n = strlen(args + off);
      mp_obj_list_append(argv, mp_obj_new_str(args + off, n));
      off += n + 1;
    }
    mp_store_global(MP_QSTR_argv, argv);
    mp_store_global(MP_QSTR___file__, mp_obj_new_str(args, strlen(args)));
    mp_obj_t api =
        mp_import_name(MP_QSTR_uapi, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
    mp_store_global(MP_QSTR_open, mp_load_attr(api, MP_QSTR_File));
    mp_store_global(MP_QSTR_fd, mp_load_attr(api, MP_QSTR_fd));
    input = (const byte *)args + arglen;
    remaining = inlen;
    qstr name = qstr_from_str(args);
    if (kind == REPL)
      repl(src, name);
    eval_source(src, len, name, false);
    nlr_pop();
    finish(0);
  }
  exception(MP_OBJ_FROM_PTR(nlr.ret_val));
  finish(1);
}
