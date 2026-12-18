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

static Obj app(size_t n, Obj const *args) {
  long op = number(args[0]);
  long result;
  if (op == 0 && n == 3) {
    size_t off = number(args[1]), size = number(args[2]);
    if (off > boot->pack_size || size > boot->pack_size - off)
      os_error(2);
    return bytestring((void *)(boot->pack + off), size);
  }
  if (op == 1 && n == 2)
    result = app_new(utf8(args[1]));
  else if (op == 2 && n == 3) {
    Span frame;
    span(args[2], &frame, 1);
    if (frame.len != APP_CONTEXT)
      invalid("context length");
    struct {
      unsigned char raw[APP_CONTEXT];
    } __attribute__((aligned(16))) local;
    memcpy(local.raw, frame.buf, APP_CONTEXT);
    result = app_run(valid_pid(args[1]), local.raw);
    memcpy(frame.buf, local.raw, APP_CONTEXT);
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
    if (action == -2)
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
METHOD(app, 2, 5)
