#include "bindings.h"
#include "hal.h"
#include "memory.h"
#include "version.h"
static Obj ticks(size_t nargs, Obj const *args) {

  return unsigned_integer(timer_ticks * 10);
}
METHOD(ticks, 0, 0)
static Obj check_timer(size_t nargs, Obj const *args) {
  const char *source = timer_probe();
  return source ? string(source, strlen(source)) : Py_None;
}
METHOD(check_timer, 0, 0)
static Obj local_timer(size_t nargs, Obj const *args) {
  return boolean(start_local_timer());
}
METHOD(local_timer, 0, 0)
static Obj memory(size_t nargs, Obj const *args) {

  Obj v[4] = {unsigned_integer(physical_total), unsigned_integer(physical_free),
              unsigned_integer(physical_initial - physical_free),
              unsigned_integer(boot->heap_size)};
  return tuple(4, v);
}
METHOD(memory, 0, 0)
static Obj allocate(size_t nargs, Obj const *args) {
  Obj n = args[0];

  long pages = number(n);
  if (pages <= 0)
    invalid("page count must be positive");
  uint64_t p = alloc_pages(pages);
  if (!p)
    raise_error(PyExc_MemoryError, "physical pages exhausted");
  return unsigned_integer(p);
}
METHOD(allocate, 1, 1)
static Obj serial_read(size_t nargs, Obj const *args) {

  unsigned status = in8(0x3fd);
  return integer(status != 255 && (status & 1) ? in8(0x3f8) : -1);
}
METHOD(serial_read, 0, 0)
static Obj usb_input(size_t nargs, Obj const *args) {
  long code = number(args[0]);
  if (code < 0 || code > 511 || !(boot->flags & (USB_BOOT | PROTECT)))
    invalid("USB input");
  input_push(code);
  return Py_None;
}
METHOD(usb_input, 1, 1)
static Obj key_read(size_t nargs, Obj const *args) {
  return integer(keyboard_read());
}
METHOD(key_read, 0, 0)
static Obj idle(size_t nargs, Obj const *args) {

  __asm__ volatile("hlt");
  return Py_None;
}
METHOD(idle, 0, 0)
static Obj framebuffer(size_t nargs, Obj const *args) {

  Obj v[4] = {integer(boot->framebuffer ? boot->width : 0),
              integer(boot->height), integer(boot->stride),
              integer(boot->pixel_format)};
  return tuple(4, v);
}
METHOD(framebuffer, 0, 0)
// Privileged driver has checked the QEMU BAR, VRAM size and read-back.
// Update the bounds used by the compositor, text console and panic renderer.
static Obj scanout(size_t nargs, Obj const *args) {
  long w = number(args[0]), h = number(args[1]);
  if (w < 800 || w > 1920 || h < 600 || h > 1080 || (w & 7) ||
      !boot->framebuffer || boot->framebuffer > 0x100000000ULL - (8 << 20) ||
      boot->pixel_format != 1)
    invalid("invalid VGA geometry");
  boot->framebuffer_size = w * h * 4;
  boot->width = boot->stride = w;
  boot->height = h;
  return Py_None;
}
METHOD(scanout, 2, 2)
static uint32_t color(Obj obj) {
  uint32_t rgb = number(obj) & 0xffffff;
  if (boot->pixel_format == 0)
    return ((rgb & 255) << 16) | (rgb & 0xff00) | (rgb >> 16);
  return rgb;
}
static void bounds(int x, int y, int w, int h) {
  if (!boot->framebuffer)
    raise_error(PyExc_RuntimeError, "GOP unavailable");
  if (!framebuffer_bounds(boot, x, y, w, h))
    invalid("framebuffer bounds");
}
static Obj fill(size_t n, const Obj *a) {
  (void)n;
  int x = number(a[0]), y = number(a[1]), w = number(a[2]), h = number(a[3]);
  bounds(x, y, w, h);
  uint32_t c = color(a[4]);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (int j = y; j < y + h; j++)
    for (int i = x; i < x + w; i++)
      fb[j * boot->stride + i] = c;
  return Py_None;
}
METHOD(fill, 5, 5)
static Obj glyph(size_t n, const Obj *a) {
  (void)n;
  int x = number(a[0]), y = number(a[1]);
  Span buf;
  span(a[2], &buf, 0);
  if (buf.len != 8)
    invalid("glyph must have eight rows");
  bounds(x, y, 8, 16);
  uint32_t fg = color(a[3]), bg = color(a[4]);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (int j = 0; j < 16; j++)
    for (int i = 0; i < 8; i++)
      fb[(y + j) * boot->stride + x + i] =
          (((uint8_t *)buf.buf)[j / 2] & (1 << i)) ? fg : bg;
  return Py_None;
}
METHOD(glyph, 5, 5)
static Obj scroll(size_t nargs, Obj const *args) {
  Obj rows = args[0];
  Obj background = args[1];

  int r = number(rows);
  if (r <= 0 || r > (int)boot->height)
    invalid("scroll bounds");
  bounds(0, 0, boot->width, boot->height);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (unsigned y = 0; y < boot->height - r; y++)
    for (unsigned x = 0; x < boot->width; x++)
      fb[y * boot->stride + x] = fb[(y + r) * boot->stride + x];
  uint32_t c = color(background);
  for (unsigned y = boot->height - r; y < boot->height; y++)
    for (unsigned x = 0; x < boot->width; x++)
      fb[y * boot->stride + x] = c;
  return Py_None;
}
METHOD(scroll, 2, 2)
static Obj arm_restart(size_t nargs, Obj const *args) {

  panic_allow_restart();
  return Py_None;
}
METHOD(arm_restart, 0, 0)
static Obj manual_panic(size_t nargs, Obj const *args) { panic_manual(); }
METHOD(manual_panic, 0, 0)
static Obj reboot(size_t nargs, Obj const *args) {

  // Only the Windows WHPX launcher supplies the W marker and exit port.
  // It restarts the VM with the same disks and variable store on status 85.
  if (boot->flags & HOST_RESET)
    out8(0x501, 42);
  out8(0xcf9, 6);
  panic("platform reset returned");
}
METHOD(reboot, 0, 0)
static Obj power_down(size_t nargs, Obj const *args) {
  if (nargs && !number(args[0])) {
    for (;;)
      __asm__ volatile("cli; hlt");
  }
  /* QEMU q35 ICH9 PM control register, no general ACPI claim. */
  out8(0x604, 0);
  __asm__ volatile("outw %0,%1" ::"a"((uint16_t)0x2000), "Nd"((uint16_t)0x604));
  raise_error(PyExc_RuntimeError, "Q35 poweroff unsupported on this platform");
}
METHOD(power_down, 0, 1)
static Obj vendor(size_t nargs, Obj const *args) {

  uint32_t a, b, c, d;
  __asm__ volatile("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(0));
  char v[12];
  __builtin_memcpy(v, &b, 4);
  __builtin_memcpy(v + 4, &d, 4);
  __builtin_memcpy(v + 8, &c, 4);
  return string(v, 12);
}
METHOD(vendor, 0, 0)
static Obj features(size_t nargs, Obj const *args) {

  uint32_t a, b, c, d;
  __asm__ volatile("cpuid"
                   : "=a"(a), "=b"(b), "=c"(c), "=d"(d)
                   : "a"(1), "c"(0));
  Obj v[2] = {unsigned_integer(c), unsigned_integer(d)};
  return tuple(2, v);
}
METHOD(features, 0, 0)
static Obj in_port(size_t nargs, Obj const *args) {
  Obj p = args[0];

  long port = number(p);
  if (port < 0 || port > 65535)
    invalid("port bounds");
  return integer(in8(port));
}
METHOD(in_port, 1, 1)
static Obj out_port(size_t nargs, Obj const *args) {
  Obj p = args[0];
  Obj v = args[1];

  long port = number(p), value = number(v);
  if (port < 0 || port > 65535 || value < 0 || value > 255)
    invalid("port/value bounds");
  out8(port, value);
  return Py_None;
}
METHOD(out_port, 2, 2)
static Obj interrupt_mask(size_t nargs, Obj const *args) {
  Obj enable = args[0];

  if (PyObject_IsTrue(enable))
    __asm__ volatile("sti");
  else
    __asm__ volatile("cli");
  return Py_None;
}
METHOD(interrupt_mask, 1, 1)
/* Development diagnostics: real CPU exceptions, kernel privilege only. */
static Obj test_fault(size_t nargs, Obj const *args) {
  Obj kind = args[0];

  const char *s = utf8(kind);
  if (!strcmp(s, "divide"))
    __asm__ volatile(
        "xor %%edx,%%edx; mov $1,%%eax; xor %%ecx,%%ecx; div %%ecx" ::
            : "rax", "rcx", "rdx");
  else if (!strcmp(s, "opcode"))
    __asm__ volatile("ud2");
  else if (!strcmp(s, "protection"))
    __asm__ volatile("mov $0xffff,%%ax; mov %%ax,%%ds" ::: "rax");
  else if (!strcmp(s, "page")) {
    volatile uint64_t v = *(volatile uint64_t *)0x100001000ULL;
    (void)v;
  } else if (!strcmp(s, "double"))
    __asm__ volatile("movabs $0x100001000,%%rsp; ud2" ::: "memory");
  else
    invalid("unknown test fault");
  panic("test fault failed to fault");
}
METHOD(test_fault, 1, 1)
extern size_t mapped;
static Obj heap_usage(size_t nargs, Obj const *args) {
  return unsigned_integer(mapped);
}
METHOD(heap_usage, 0, 0)
#include "composite.h"
#include "hardware.h"
#include "pixels.h"
#include "process_api.h"
#include "net.h"

static Obj boot_info_api(size_t nargs, Obj const *args) {
  unsigned a,b,c,d;
  __asm__ volatile("cpuid":"=a"(a),"=b"(b),"=c"(c),"=d"(d):"a"(1));
  char vendor[48]={0};
  for (unsigned i=0;i<47 && boot->firmware[i];i++)
    vendor[i]=boot->firmware[i]<128?boot->firmware[i]:'?';
  Obj fields[]={integer(boot->flags),string(boot->params,strlen(boot->params)),
    string(boot->identity,strlen(boot->identity)),unsigned_integer(boot->pack_size),
    unsigned_integer(boot->map_size/boot->desc_size),string(vendor,strlen(vendor)),
    unsigned_integer(boot->revision),unsigned_integer(boot->fw_revision),
    unsigned_integer(a),unsigned_integer(boot->framebuffer)};
  return tuple(10,fields);
}
METHOD(boot_info_api,0,0)
static Obj board_info(size_t nargs, Obj const *args) {
  Obj names[] = {string(boot->product, strnlen(boot->product, 64)),
                 string(boot->board, strnlen(boot->board, 64))};
  return tuple(2, names);
}
METHOD(board_info, 0, 0)

static PyMethodDef methods[] = {
    {"boot_info",wrap_boot_info_api,METH_VARARGS,NULL},
    {"board_info", wrap_board_info, METH_VARARGS, NULL},
    {"net",wrap_net,METH_VARARGS,NULL},
    {"app", wrap_app, METH_VARARGS, NULL},
    {"pixels", wrap_pixels, METH_VARARGS, NULL},
    {"mask", wrap_mask, METH_VARARGS, NULL},
    {"present", wrap_present, METH_VARARGS, NULL},
    {"usb_input", wrap_usb_input, METH_VARARGS, NULL},
    {"input_byte", wrap_input_byte, METH_VARARGS, NULL},
    {"input_info", wrap_input_info, METH_VARARGS, NULL},
    {"layer", wrap_layer, METH_VARARGS, NULL},
    {"sprite", wrap_sprite, METH_VARARGS, NULL},
    {"ramp", wrap_ramp, METH_VARARGS, NULL},
    {"clock_start", wrap_clock_start, METH_VARARGS, NULL},
    {"platform", wrap_hw_platform, METH_VARARGS, NULL},
    {"region", wrap_hw_region, METH_VARARGS, NULL},
    {"firmware", wrap_hw_firmware, METH_VARARGS, NULL},
    {"iomap", wrap_hw_iomap, METH_VARARGS, NULL},
    {"physical", wrap_hw_physical, METH_VARARGS, NULL},
    {"reg", wrap_hw_reg, METH_VARARGS, NULL},
    {"port", wrap_hw_port, METH_VARARGS, NULL},
    {"ide_read", wrap_hw_ide_read, METH_VARARGS, NULL},
    {"dma_copy", wrap_hw_dma_copy, METH_VARARGS, NULL},
    {"fence", wrap_hw_fence, METH_VARARGS, NULL},
    {"irqs", wrap_hw_irqs, METH_VARARGS, NULL},
    {"apic", wrap_hw_apic, METH_VARARGS, NULL},
    {"fb_read", wrap_hw_fb_read, METH_VARARGS, NULL},
    {"user_ticks", wrap_sampled_ticks, METH_VARARGS, NULL},
    {"spawn", wrap_py_spawn, METH_VARARGS, NULL},
    {"process_line", wrap_py_line, METH_VARARGS, NULL},
    {"process_control", wrap_py_control, METH_VARARGS, NULL},
    {"processes", wrap_py_processes, METH_VARARGS, NULL},
    {"start_cpu", wrap_start_cpu, METH_VARARGS, NULL},
    {"cpu_info", wrap_cpu_info, METH_VARARGS, NULL},
    {"dispatch", wrap_dispatch, METH_VARARGS, NULL},
    {"request", wrap_request, METH_VARARGS, NULL},
    {"reply", wrap_reply, METH_VARARGS, NULL},
    {"pending", wrap_pending, METH_VARARGS, NULL},
    {"ticks_ms", wrap_ticks, METH_VARARGS, NULL},
    {"check_timer", wrap_check_timer, METH_VARARGS, NULL},
    {"local_timer", wrap_local_timer, METH_VARARGS, NULL},
    {"memory", wrap_memory, METH_VARARGS, NULL},
    {"alloc_pages", wrap_allocate, METH_VARARGS, NULL},
    {"serial_read", wrap_serial_read, METH_VARARGS, NULL},
    {"keyboard_read", wrap_key_read, METH_VARARGS, NULL},
    {"idle", wrap_idle, METH_VARARGS, NULL},
    {"scanout", wrap_scanout, METH_VARARGS, NULL},
    {"framebuffer", wrap_framebuffer, METH_VARARGS, NULL},
    {"fill", wrap_fill, METH_VARARGS, NULL},
    {"glyph", wrap_glyph, METH_VARARGS, NULL},
    {"scroll", wrap_scroll, METH_VARARGS, NULL},
    {"_arm_restart", wrap_arm_restart, METH_VARARGS, NULL},
    {"panic", wrap_manual_panic, METH_VARARGS, NULL},
    {"reboot", wrap_reboot, METH_VARARGS, NULL},
    {"shutdown", wrap_power_down, METH_VARARGS, NULL},
    {"vendor", wrap_vendor, METH_VARARGS, NULL},
    {"features", wrap_features, METH_VARARGS, NULL},
    {"in8", wrap_in_port, METH_VARARGS, NULL},
    {"out8", wrap_out_port, METH_VARARGS, NULL},
    {"interrupt_mask", wrap_interrupt_mask, METH_VARARGS, NULL},
    {"_test_fault", wrap_test_fault, METH_VARARGS, NULL},
    {"heap_usage", wrap_heap_usage, METH_VARARGS, NULL},
    {NULL}};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "pyhal", NULL, -1,
                                 methods};
PyObject *PyInit_pyhal(void) {
  Obj m = PyModule_Create(&def);
  if (!m)
    return NULL;
  PyModule_AddStringConstant(m, "VERSION", PYOS_VERSION);
  PyModule_AddStringConstant(m, "BUILD_TYPE", PYOS_BUILD_TYPE);
  PyModule_AddIntConstant(m, "DEBUG_LOGGING", PYOS_DEBUG_LOGGING);
  return m;
}
