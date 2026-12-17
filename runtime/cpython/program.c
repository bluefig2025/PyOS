#include "process_abi.h"
#include "user.h"
#include "version.h"
#include <Python.h>
static int is_service;
static PyObject *service(PyObject *m, PyObject *u) {
  return PyBool_FromLong(is_service);
}
static char message[MESSAGE_SIZE];
static const char *input;
static size_t remaining;
static PyObject *failure(long rc) {
  errno = -rc;
  return PyErr_SetFromErrno(PyExc_OSError);
}
static PyObject *exchange(PyObject *m, PyObject *data) {
  char *s;
  Py_ssize_t n;
  if (PyBytes_AsStringAndSize(data, &s, &n) < 0)
    return NULL;
  if (n > MESSAGE_SIZE)
    return failure(-EINVAL);
  memcpy(message, s, n);
  long r = call(SYS_CALL, (long)message, n);
  return r < 0 ? failure(r) : PyBytes_FromStringAndSize(message, r);
}
static PyObject *get_cpu(PyObject *m, PyObject *u) {
  return PyLong_FromLong(call(SYS_CPU, 0, 0));
}
static PyObject *get_pid(PyObject *m, PyObject *u) {
  return PyLong_FromLong(call(SYS_PID, 0, 0));
}
static PyObject *ticks(PyObject *m, PyObject *u) {
  return PyLong_FromLong(call(SYS_TICKS, 0, 0));
}
static PyObject *version(PyObject *m, PyObject *u) {
  return PyUnicode_FromString(PYOS_VERSION);
}
static PyObject *sleep_ms(PyObject *m, PyObject *value) {
  long ms = PyLong_AsLong(value);
  if (PyErr_Occurred())
    return NULL;
  long r = call(SYS_SLEEP, ms, 0);
  if (r < 0)
    return failure(r);
  Py_RETURN_NONE;
}
static PyObject *read_input(PyObject *m, PyObject *args) {
  int fd, n;
  if (!PyArg_ParseTuple(args, "ii", &fd, &n))
    return NULL;
  if (fd || n < 0)
    return failure(-EINVAL);
  if (n > remaining)
    n = remaining;
  PyObject *r = PyBytes_FromStringAndSize(input, n);
  remaining -= n;
  input += n;
  return r;
}
static PyObject *write_output(PyObject *m, PyObject *args) {
  int fd;
  const char *s;
  Py_ssize_t n;
  if (!PyArg_ParseTuple(args, "is#", &fd, &s, &n))
    return NULL;
  if (fd != 1 && fd != 2)
    return failure(-EBADF);
  for (Py_ssize_t i = 0; i < n; i += 1024)
    if (call(SYS_WRITE, (long)(s + i), n - i > 1024 ? 1024 : n - i) < 0)
      return failure(-EIO);
  return PyLong_FromLong(n);
}
static PyMethodDef methods[] = {{"service", service, METH_NOARGS, NULL},
                                {"exchange", exchange, METH_O, NULL},
                                {"read", read_input, METH_VARARGS, NULL},
                                {"write", write_output, METH_VARARGS, NULL},
                                {"getpid", get_pid, METH_NOARGS, NULL},
                                {"cpu", get_cpu, METH_NOARGS, NULL},
                                {"version", version, METH_NOARGS, NULL},
                                {"sleep_ms", sleep_ms, METH_O, NULL},
                                {"ticks_ms", ticks, METH_NOARGS, NULL},
                                {NULL}};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "process", NULL, -1,
                                 methods};
PyObject *PyInit_process(void) { return PyModule_Create(&def); }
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
extern void python_start(void);
static void error(void) {
  if (PyErr_ExceptionMatches(PyExc_SystemExit)) {
    PyObject *exc = PyErr_GetRaisedException(),
             *status = PyObject_GetAttrString(exc, "code");
    finish(status == Py_None                ? 0
           : status && PyLong_Check(status) ? PyLong_AsLong(status)
                                            : 1);
  }
  PyErr_Print();
}
static void evaluate(const char *src, size_t n, const char *name, int repl) {
  PyObject *main = PyImport_AddModule("__main__"),
           *dict = PyModule_GetDict(main);
  char *data = PyMem_Malloc(n + 1);
  if (!data) {
    PyErr_NoMemory();
    error();
    finish(1);
  }
  memcpy(data, src, n);
  data[n] = 0;
  PyObject *code =
      Py_CompileString(data, name, repl ? Py_single_input : Py_file_input);
  PyMem_Free(data);
  PyObject *result = code ? PyEval_EvalCode(code, dict, dict) : NULL;
  Py_XDECREF(code);
  if (!result) {
    error();
    if (!repl)
      finish(1);
  }
  Py_XDECREF(result);
}
__attribute__((noreturn)) void user_start(size_t len, unsigned kind,
                                          size_t arglen, size_t inlen) {
  if (kind && kind != SERVICE && kind != REPL)
    probe(kind);
  const char *src = (void *)(USER_BASE + USER_SOURCE), *args = src + len;
  is_service = kind == SERVICE;
  input = args + arglen;
  remaining = inlen;
  python_start();
  PyObject *argv = PyList_New(0);
  if (!argv) {
    error();
    finish(1);
  }
  for (size_t i = 0; i < arglen; i += strlen(args + i) + 1) {
    PyObject *s = PyUnicode_FromString(args + i);
    if (!s || PyList_Append(argv, s) < 0) {
      error();
      finish(1);
    }
    Py_DECREF(s);
  }
  if (PySys_SetObject("argv", argv) < 0) {
    error();
    finish(1);
  }
  Py_DECREF(argv);
  if (PyRun_SimpleString("import user_boot\nfrom user_boot import "
                         "fd,argv\n__file__=argv[0]\n") < 0)
    finish(1);
  if (kind == REPL) {
    for (;;) {
      long n = call(SYS_LINE, 0, 0);
      if (n <= 0)
        finish(0);
      evaluate(src, n, "<stdin>", 1);
    }
  }
  evaluate(src, len, args, 0);
  finish(0);
}
