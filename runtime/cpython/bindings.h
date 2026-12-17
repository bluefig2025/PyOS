// Fixed-size conversion scope for the single interpreter in this address
// space. A failed argument conversion drops all partial results. Handlers
// never run Python callbacks or accept untrusted buffer exporters.
#include <Python.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef PyObject *Obj;
typedef unsigned char byte;
typedef struct {
  void *buf;
  size_t len;
} Span;
static struct scope {
  jmp_buf error;
  Obj refs[640];
  unsigned used;
  struct scope *previous;
} *scope;
static __attribute__((noreturn)) void fail(void) { longjmp(scope->error, 1); }
static __attribute__((noreturn)) void raise_error(Obj type, const char *msg) {
  PyErr_SetString(type, msg);
  fail();
}
static __attribute__((noreturn)) void invalid(const char *msg) {
  raise_error(PyExc_ValueError, msg);
}
static __attribute__((noreturn)) void os_error(int code) {
  errno = code;
  PyErr_SetFromErrno(PyExc_OSError);
  fail();
}
static Obj keep(Obj x) {
  if (!x)
    fail();
  if (scope->used >= 640) {
    Py_DECREF(x);
    PyErr_NoMemory();
    fail();
  }
  scope->refs[scope->used++] = x;
  return x;
}
static long number(Obj x) {
  if (!PyLong_Check(x))
    invalid("integer required");
  long r = PyLong_AsLong(x);
  if (PyErr_Occurred())
    fail();
  return r;
}
static Obj integer(long n) { return keep(PyLong_FromLong(n)); }
static Obj unsigned_integer(uint64_t n) {
  return keep(PyLong_FromUnsignedLongLong(n));
}
static Obj boolean(int b) { return b ? Py_True : Py_False; }
static Obj string(const char *s, size_t n) {
  return keep(PyUnicode_FromStringAndSize(s, n));
}
static Obj bytestring(const void *s, size_t n) {
  return keep(PyBytes_FromStringAndSize(s, n));
}
static Obj tuple(size_t n, Obj *a) {
  Obj x = keep(PyTuple_New(n));
  for (size_t i = 0; i < n; i++)
    PyTuple_SET_ITEM(x, i, Py_NewRef(a[i]));
  return x;
}
static void append(Obj list, Obj item) {
  if (PyList_Append(list, item))
    fail();
}
static const char *utf8(Obj x) {
  if (!PyUnicode_Check(x))
    invalid("string required");
  const char *s = PyUnicode_AsUTF8(x);
  if (!s)
    fail();
  return s;
}
static const char *raw(Obj x, size_t *n) {
  if (PyUnicode_Check(x)) {
    Py_ssize_t len;
    const char *s = PyUnicode_AsUTF8AndSize(x, &len);
    if (!s)
      fail();
    *n = len;
    return s;
  }
  if (!PyBytes_Check(x))
    invalid("bytes or string required");
  *n = PyBytes_GET_SIZE(x);
  return PyBytes_AS_STRING(x);
}
static void span(Obj x, Span *s, int writable) {
  if (PyByteArray_Check(x)) {
    s->buf = PyByteArray_AS_STRING(x);
    s->len = PyByteArray_GET_SIZE(x);
  } else if (!writable && PyBytes_Check(x)) {
    s->buf = PyBytes_AS_STRING(x);
    s->len = PyBytes_GET_SIZE(x);
  } else
    invalid("invalid buffer");
}
static void array_items(Obj x, size_t *n, Obj **items) {
  if (!PyTuple_Check(x) && !PyList_Check(x))
    invalid("expected tuple or list");
  *n = PySequence_Fast_GET_SIZE(x);
  *items = PySequence_Fast_ITEMS(x);
}
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
// Each handler returns a borrowed reference valid until scope cleanup.
typedef Obj (*Handler)(size_t, Obj const *);
// Keep the owning frame outside the function that calls setjmp.
static Obj convert(Handler fn, Py_ssize_t n, Obj args) {
  if (setjmp(scope->error))
    return NULL;
  return Py_NewRef(fn(n, ((PyTupleObject *)args)->ob_item));
}
static Obj invoke(Handler fn, Obj args, int lo, int hi) {
  Py_ssize_t n = PyTuple_GET_SIZE(args);
  if (n < lo || n > hi)
    return PyErr_Format(PyExc_TypeError, "expected %d..%d arguments", lo, hi);
  struct scope frame;
  frame.previous = scope;
  frame.used = 0;
  scope = &frame;
  Obj result = convert(fn, n, args);
  while (scope->used)
    Py_DECREF(scope->refs[--scope->used]);
  scope = frame.previous;
  return result;
}
#define METHOD(name, low, high)                                                \
  static Obj wrap_##name(Obj self, Obj args) {                                 \
    return invoke(name, args, low, high);                                      \
  }
