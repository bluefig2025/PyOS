#include "process.h"
#include "process_abi.h"

static mp_obj_t sampled_ticks(void) {
  return mp_obj_new_int_from_ull(user_ticks);
}
static MP_DEFINE_CONST_FUN_OBJ_0(sampled_ticks_obj, sampled_ticks);
static mp_obj_t py_spawn(size_t n, const mp_obj_t *a) {
  size_t len, arglen;
  const char *src = mp_obj_str_get_data(a[1], &len);
  const char *args = mp_obj_str_get_data(a[2], &arglen);
  mp_int_t kind = mp_obj_get_int(a[3]);
  if (kind < 0 || kind > INT32_MAX)
    mp_raise_ValueError(MP_ERROR_TEXT("process kind"));
  size_t inlen = 0;
  const char *input = n == 5 ? mp_obj_str_get_data(a[4], &inlen) : "";
  int pid = process_spawn(mp_obj_str_get_str(a[0]), src, len, args, arglen,
                          kind, input, inlen);
  if (pid < 0)
    mp_raise_OSError(-pid);
  return mp_obj_new_int(pid);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(py_spawn_obj, 4, 5, py_spawn);
static uint32_t valid_pid(mp_obj_t obj) {
  mp_int_t pid = mp_obj_get_int(obj);
  if (pid < 1 || pid > INT32_MAX)
    mp_raise_ValueError(MP_ERROR_TEXT("invalid PID"));
  return pid;
}
static mp_obj_t py_line(mp_obj_t id, mp_obj_t text) {
  size_t len;
  const char *s = mp_obj_str_get_data(text, &len);
  int r = process_line(valid_pid(id), s, len);
  if (r < 0)
    mp_raise_OSError(-r);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(py_line_obj, py_line);
static mp_obj_t py_control(mp_obj_t id, mp_obj_t reap) {
  uint32_t pid = valid_pid(id);
  int r = mp_obj_is_true(reap) ? process_reap(pid) : process_stop(pid);
  if (r < 0)
    mp_raise_OSError(-r);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(py_control_obj, py_control);
static mp_obj_t py_processes(size_t n, const mp_obj_t *a) {
  uint32_t pid = n ? valid_pid(a[0]) : 0;
  mp_obj_t list = mp_obj_new_list(0, NULL);
  static char data[OUTPUT_SIZE];
  static const char *names[] = {"free",    "ready",  "sleeping", "input",
                                "request", "exited", "faulted",  "killed"};
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct process_info info;
    if (!process_snapshot(i, &info, pid ? data : NULL) ||
        (pid && pid != info.pid))
      continue;
    const char *state = names[info.state];
    mp_obj_t row[] = {mp_obj_new_int(info.pid),
                      mp_obj_new_str(info.name, strlen(info.name)),
                      mp_obj_new_str(state, strlen(state)),
                      mp_obj_new_int_from_uint(info.slices),
                      mp_obj_new_int_from_uint(info.preemptions),
                      mp_obj_new_int(info.status),
                      mp_obj_new_int_from_ull(info.fault_at),
                      mp_obj_new_int_from_ull(info.error),
                      mp_obj_new_int_from_ull(info.rip),
                      mp_obj_new_int_from_uint(info.dropped),
                      pid ? mp_obj_new_bytes((const byte *)data, info.length)
                          : mp_const_none,
                      mp_obj_new_int(info.cpus),
                      mp_obj_new_bool(info.service)};
    mp_obj_t record = mp_obj_new_tuple(MP_ARRAY_SIZE(row), row);
    if (pid)
      return record;
    mp_obj_list_append(list, record);
  }
  if (pid)
    mp_raise_OSError(3);
  return list;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(py_processes_obj, 0, 1,
                                           py_processes);

static mp_obj_t start_cpu(mp_obj_t arg) {
  return mp_obj_new_bool(cpu_start(mp_obj_get_int(arg)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(start_cpu_obj, start_cpu);
static mp_obj_t cpu_info(void) {
  mp_obj_t result[CPU_LIMIT];
  unsigned count = cpu_count();
  for (unsigned i = 0; i < count; i++)
    result[i] = mp_obj_new_int_from_ull(cpu_ticks(i));
  return mp_obj_new_tuple(count, result);
}
static MP_DEFINE_CONST_FUN_OBJ_0(cpu_info_obj, cpu_info);
static mp_obj_t dispatch(mp_obj_t id) {
  process_dispatch(valid_pid(id));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dispatch_obj, dispatch);
static mp_obj_t request(mp_obj_t id) {
  static char buffer[MESSAGE_SIZE];
  long n = process_message(valid_pid(id), buffer, sizeof(buffer), 0);
  return n < 0 ? mp_const_none : mp_obj_new_bytes((byte *)buffer, n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(request_obj, request);
static mp_obj_t reply(mp_obj_t id, mp_obj_t message) {
  size_t n;
  const char *data = mp_obj_str_get_data(message, &n);
  long r = process_message(valid_pid(id), (char *)data, n, 1);
  if (r < 0)
    mp_raise_OSError(-r);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(reply_obj, reply);

static mp_obj_t pending(void) {
  mp_obj_t list = mp_obj_new_list(0, NULL);
  for (unsigned i = 0; i < PROCESS_LIMIT; i++) {
    struct process_info p;
    if (process_snapshot(i, &p, NULL) &&
        (p.state > REQUEST || (!p.service && p.state == REQUEST))) {
      mp_obj_t row[] = {mp_obj_new_int(p.pid),
                        mp_obj_new_bool(p.state != REQUEST)};
      mp_obj_list_append(list, mp_obj_new_tuple(2, row));
    }
  }
  return list;
}
static MP_DEFINE_CONST_FUN_OBJ_0(pending_obj, pending);
