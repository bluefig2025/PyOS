#include "version.h"
#include <Python.h>
#include <sys/random.h>
#ifdef USER
#include "process_abi.h"
extern PyObject *PyInit_process(void);
#else
#include "hal.h"
extern PyObject *PyInit_pyhal(void);
#endif
extern void libc_start(void);
extern void runtime_exit(long) __attribute__((noreturn));
extern const struct _frozen frozen[];
static void check(PyStatus status) {
  if (PyStatus_Exception(status)) {
    fprintf(stderr, "CPython init: %s: %s\n", status.func, status.err_msg);
    runtime_exit(125);
  }
}
void python_start(void) {
  libc_start();
#ifdef USER
  PyImport_AppendInittab("process", PyInit_process);
#else
  PyImport_AppendInittab("pyhal", PyInit_pyhal);
  serial_write("Starting CPython\n", 17);
#endif
  PyImport_FrozenModules = frozen;
  PyPreConfig pre;
  PyPreConfig_InitIsolatedConfig(&pre);
  pre.utf8_mode = 1;
  check(Py_PreInitialize(&pre));
  PyConfig cfg;
  PyConfig_InitIsolatedConfig(&cfg);
  cfg.site_import = 0;
  cfg.install_signal_handlers = 0;
  cfg.write_bytecode = 0;
  cfg.buffered_stdio = 0;
  cfg.use_frozen_modules = 1;
  cfg.module_search_paths_set = 1;
  cfg.parse_argv = 0;
  // CPython must also bootstrap on virtual CPUs without RDRAND.
  unsigned int seed;
  cfg.use_hash_seed = 1;
  cfg.hash_seed = getrandom(&seed, sizeof seed, 0) == sizeof seed ? seed : 0;
  check(PyConfig_SetString(&cfg, &cfg.program_name, L"/bin/python"));
  check(PyConfig_SetString(&cfg, &cfg.home, L"/"));
  check(Py_InitializeFromConfig(&cfg));
  PyConfig_Clear(&cfg);
  if (PyRun_SimpleString("import sys\nsys.platform='pyos'\n") < 0)
    runtime_exit(125);
}
#ifndef USER
void runtime_start(void) {
  python_start();
  printf("CPython initialized: %s\n", Py_GetVersion());
  PyObject *mod = PyImport_ImportModule("kernel.main");
  if (!mod) {
    PyObject *exc = PyErr_GetRaisedException();
    PyObject *tb = PyImport_ImportModule("traceback");
    PyObject *lines =
        tb ? PyObject_CallMethod(tb, "format_exception", "O", exc) : NULL;
    PyObject *separator = lines ? PyUnicode_FromString("") : NULL;
    PyObject *text = separator ? PyUnicode_Join(separator, lines) : NULL;
    Py_XDECREF(separator);
    if (!text) {
      PyErr_Clear();
      PyErr_DisplayException(exc);
      text = PyObject_Str(exc);
    }
    Py_ssize_t len = 0;
    const char *s = text ? PyUnicode_AsUTF8AndSize(text, &len) : NULL;
    if (!s)
      panic("CPython exception");
    serial_write(s, len);
    size_t skip = len > 4096 ? len - 4096 : 0;
    panic_python(s + skip, len - skip);
  }
  panic("kernel returned");
}
#endif
