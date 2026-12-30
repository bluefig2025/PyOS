#include "process.h"
#include "process_abi.h"

static Obj sampled_ticks(size_t nargs, Obj const *args) {

  return unsigned_integer(user_ticks);
}
METHOD(sampled_ticks, 0, 0)
static Obj py_spawn(size_t n, const Obj *a) {
  size_t len, arglen;
  const char *src = raw(a[1], &len);
  const char *args = raw(a[2], &arglen);
  long kind = number(a[3]);
  if (kind < 0 || kind > INT32_MAX)
    invalid("process kind");
  size_t inlen = 0;
  const char *input = n == 5 ? raw(a[4], &inlen) : "";
  int pid =
      process_spawn(utf8(a[0]), src, len, args, arglen, kind, input, inlen);
  if (pid < 0)
    os_error(-pid);
  return integer(pid);
}
METHOD(py_spawn, 4, 5)
static uint32_t valid_pid(Obj obj) {
  long pid = number(obj);
  if (pid < 1 || pid > INT32_MAX)
    invalid("invalid PID");
  return pid;
}
static Obj py_line(size_t nargs, Obj const *args) {
  Obj id = args[0];
  Obj text = args[1];

  size_t len;
  const char *s = raw(text, &len);
  int r = process_line(valid_pid(id), s, len);
  if (r < 0)
    os_error(-r);
  return Py_None;
}
METHOD(py_line, 2, 2)
static Obj py_control(size_t nargs, Obj const *args) {
  Obj id = args[0];
  Obj reap = args[1];

  uint32_t pid = valid_pid(id);
  if (!PyBool_Check(reap))
    invalid("expected bool");
  int r = reap == Py_True ? process_reap(pid) : process_stop(pid);
  if (r < 0)
    os_error(-r);
  return Py_None;
}
METHOD(py_control, 2, 2)
static Obj py_processes(size_t n, const Obj *a) {
  uint32_t pid = n ? valid_pid(a[0]) : 0;
  Obj list = keep(PyList_New(0));
  static char data[OUTPUT_SIZE];
  static const char *names[] = {"free",    "ready",  "sleeping", "input",
                                "request", "exited", "faulted",  "killed"};
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct process_info info;
    if (!process_snapshot(i, &info, pid ? data : NULL) ||
        (pid && pid != info.pid))
      continue;
    const char *state = names[info.state];
    unsigned mark = scope->used;
    Obj row[] = {integer(info.pid),
                 string(info.name, strlen(info.name)),
                 string(state, strlen(state)),
                 unsigned_integer(info.slices),
                 unsigned_integer(info.preemptions),
                 integer(info.status),
                 unsigned_integer(info.fault_at),
                 unsigned_integer(info.error),
                 unsigned_integer(info.rip),
                 unsigned_integer(info.dropped),
                 pid ? bytestring((const byte *)data, info.length) : Py_None,
                 integer(info.cpus),
                 boolean(info.service)};
    Obj record = tuple(COUNT(row), row);
    if (pid)
      return record;
    append(list, record);
    // The list owns the tuple now. Bound temporary references per record.
    while (scope->used > mark)
      Py_DECREF(scope->refs[--scope->used]);
  }
  if (pid)
    os_error(3);
  return list;
}
METHOD(py_processes, 0, 1)

static Obj start_cpu(size_t nargs, Obj const *args) {
  Obj arg = args[0];

  return boolean(cpu_start(number(arg)));
}
METHOD(start_cpu, 1, 1)
static Obj cpu_info(size_t nargs, Obj const *args) {

  Obj result[CPU_LIMIT];
  unsigned count = cpu_count();
  for (unsigned i = 0; i < count; i++)
    result[i] = unsigned_integer(cpu_ticks(i));
  return tuple(count, result);
}
METHOD(cpu_info, 0, 0)
static Obj dispatch(size_t nargs, Obj const *args) {
  Obj id = args[0];

  process_dispatch(valid_pid(id));
  return Py_None;
}
METHOD(dispatch, 1, 1)
static Obj request(size_t nargs, Obj const *args) {
  Obj id = args[0];

  static char buffer[MESSAGE_SIZE];
  long n = process_message(valid_pid(id), buffer, sizeof(buffer), 0);
  return n < 0 ? Py_None : bytestring((byte *)buffer, n);
}
METHOD(request, 1, 1)
static Obj reply(size_t nargs, Obj const *args) {
  Obj id = args[0];
  Obj message = args[1];

  size_t n;
  const char *data = raw(message, &n);
  long r = process_message(valid_pid(id), (char *)data, n, 1);
  if (r < 0)
    os_error(-r);
  return Py_None;
}
METHOD(reply, 2, 2)

static Obj pending(size_t nargs, Obj const *args) {

  Obj list = keep(PyList_New(0));
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct process_info p;
    if (process_snapshot(i, &p, NULL) &&
        (p.state > REQUEST || (!p.service && p.state == REQUEST))) {
      Obj row[] = {integer(p.pid), boolean(p.state != REQUEST)};
      append(list, tuple(2, row));
    }
  }
  return list;
}
METHOD(pending, 0, 0)

struct backing {
  size_t size;
  uint64_t pages[];
};
static void drop_backing(Obj obj) {
  struct backing *b = PyCapsule_GetPointer(obj, "pyos.inode");
  if (!b)
    return;
  for (size_t i = 0; i < b->size; i += 4096)
    if (b->pages[i / 4096])
      app_release_frame(b->pages[i / 4096]);
  PyMem_Free(b);
}
static Obj file_pages(long op, size_t n, Obj const *args) {
  struct backing *b;
  Obj result;
  const char *src = NULL;
  size_t size = 0;
  if (op == 12 && PyLong_Check(args[1]))
    size = number(args[1]);
  else if (op == 12 || op == 14)
    src = raw(args[n - 1], &size);
  if (op == 12) {
    if (!size || size > 16 * 1024 * 1024)
      os_error(27);
    b = PyMem_Calloc(1, sizeof(*b) + ((size + 4095) / 4096) * 8);
    if (!b)
      os_error(12);
    b->size = size;
    result = PyCapsule_New(b, "pyos.inode", drop_backing);
    if (!result) {
      PyMem_Free(b);
      fail();
    }
    keep(result);
    for (size_t i = 0; i < size; i += 4096)
      if (!(b->pages[i / 4096] = app_new_frame()))
        os_error(12);
    if (!src)
      return result;
  } else {
    b = PyCapsule_GetPointer(args[1], "pyos.inode");
    if (!b)
      fail();
    if (op == 15) {
      size_t offset = number(args[5]), len = number(args[4]);
      if ((offset & 4095) || offset >= b->size ||
          len > ((b->size + 4095) & ~4095UL) - offset)
        os_error(22);
      long r = app_map_file(valid_pid(args[2]), number(args[3]), len,
                            b->pages + offset / 4096, number(args[6]));
      if (r < 0)
        os_error(-r);
      return Py_None;
    }
    if (op == 14 && size != b->size)
      os_error(22);
    result =
        op == 13 ? keep(PyBytes_FromStringAndSize(NULL, b->size)) : Py_None;
  }
  for (size_t i = 0; i < b->size; i += 4096) {
    size_t amount = b->size - i < 4096 ? b->size - i : 4096;
    void *ptr = (void *)b->pages[i / 4096];
    if (src)
      memcpy(ptr, src + i, amount);
    else
      memcpy(PyBytes_AS_STRING(result) + i, ptr, amount);
  }
  return result;
}

static Obj app(size_t n, Obj const *args) {
  long op = number(args[0]);
  long result;
  if ((op == 12 && n == 2) || (op == 13 && n == 2) || (op == 14 && n == 3) ||
      (op == 15 && n == 7))
    return file_pages(op, n, args);
  // Optical cache slabs live until the next kernel boot. Never expose
  // physical addresses to Python or borrow pages from application mappings.
  if (op == 8 && n == 1 && boot->pack_size) {
    static unsigned slabs;
    if (slabs >= 192 || (slabs >= 64 && physical_free < (1024ULL << 20)) || physical_free < (386ULL << 20))
      return Py_None;
    uint64_t page = alloc_pages(512);
    if (!page)
      return Py_None;
    slabs++;
    return keep(PyMemoryView_FromMemory((char *)page, 2 << 20, PyBUF_WRITE));
  }
  if (op == 9 && (n == 5 || n == 6)) {
    // The display broker has stopped the owner. Transfer directly from
    // its packed SHM rectangle without allocating a frame-sized temporary.
    unsigned pid = valid_pid(args[1]);
    uint64_t src = number(args[2]);
    size_t fields;
    Obj *rect;
    array_items(args[4], &fields, &rect);
    if (fields != 4)
      invalid("display rectangle");
    unsigned x = dimension(rect[0]), y = dimension(rect[1]);
    unsigned w = dimension(rect[2]), h = dimension(rect[3]);
    uint32_t *dst = region(args[3], boot->width, x, y, w, h, 1);
    if (n == 6) {
      // The supervisor serializes display calls. Compare against its clean
      // root in RAM, never against the write-combined hardware framebuffer.
      static uint32_t line[16384];
      unsigned char *flags = damage_flags(args[5], w, h);
      for (unsigned i = 0; i < h; i++, dst += boot->width) {
        long rc = app_memory(pid, src + (size_t)i * w * 4, line, w * 4, -1);
        if (rc < 0)
          os_error(-rc);
        for (unsigned j = 0; j < w; j += SPAN_PIXELS) {
          unsigned len = w - j < SPAN_PIXELS ? w - j : SPAN_PIXELS;
          unsigned k = 0;
          while (k < len && line[j + k] == dst[j + k])
            k++;
          *flags++ = k != len;
          if (k != len)
            memcpy(dst + j, line + j, len * 4);
        }
      }
      return Py_None;
    }
    unsigned rows = w == boot->width ? 1 : h;
    size_t bytes = (size_t)w * h * 4 / rows;
    for (unsigned i = 0; i < rows; i++) {
      long rc =
          app_memory(pid, src + i * bytes, dst + i * boot->width, bytes, -1);
      if (rc < 0)
        os_error(-rc);
    }
    return Py_None;
  }
  if (op == 7 && n == 1)
    return integer(boot->pack_size ? boot->optical : 0);
  if (op == 0 && n == 3) {
    size_t off = number(args[1]), size = number(args[2]);
    if (off > boot->pack_size || size > boot->pack_size - off)
      os_error(2);
    return bytestring((void *)(boot->pack + off), size);
  }
  if ((op == 1 || op == 10) && n == 2)
    result = app_new(utf8(args[1]), op == 10);
  else if (op == 6 && n == 5)
    result = app_shared(number(args[1]), number(args[2]), number(args[3]),
                        number(args[4]));
  else if (op == 5 && n == 3)
    result = app_space(valid_pid(args[1]), number(args[2]));
  else if (op == 2 && n == 3) {
    Span frame;
    span(args[2], &frame, 1);
    if (!frame.len || frame.len % APP_CONTEXT ||
        frame.len > APP_CONTEXT * CPU_LIMIT)
      invalid("context length");
    struct {
      unsigned char raw[APP_CONTEXT * CPU_LIMIT];
    } __attribute__((aligned(16))) local;
    memcpy(local.raw, frame.buf, frame.len);
    result = app_run(valid_pid(args[1]), local.raw, frame.len / APP_CONTEXT);
    memcpy(frame.buf, local.raw, frame.len);
    if (result == -3)
      return Py_None;
  } else if (op == 3 && n == 4) {
    size_t len;
    const char *s = raw(args[3], &len);
    result = app_complete(valid_pid(args[1]), number(args[2]), s, len);
  } else if (op == 4 && n == 5) {
    int action = number(args[4]);
    size_t len;
    void *p = NULL;
    if (action == -2 && PyByteArray_Check(args[3])) {
      p = PyByteArray_AS_STRING(args[3]);
      len = PyByteArray_GET_SIZE(args[3]);
    } else if (action == -2)
      p = (void *)raw(args[3], &len);
    else
      len = number(args[3]);
    Obj buf = NULL;
    if (action == -1) {
      if (len > 16 * 1024 * 1024)
        invalid("read too large");
      buf = keep(PyBytes_FromStringAndSize(NULL, len));
      p = PyBytes_AS_STRING(buf);
    }
    result = app_memory(valid_pid(args[1]), number(args[2]), p, len, action);
    if (result == 0 && buf)
      return buf;
  } else
    invalid("app operation");
  if (result < 0)
    os_error(-result);
  return integer(result);
}
METHOD(app, 1, 7)
