#include "hal.h"
#include "memory.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "version.h"
#include <string.h>
#include "py/objint.h"
static mp_obj_t ticks(void) {
  return mp_obj_new_int_from_ull(timer_ticks * 10);
}
static MP_DEFINE_CONST_FUN_OBJ_0(ticks_obj, ticks);
static mp_obj_t memory(void) {
  mp_obj_t v[4] = {mp_obj_new_int_from_ull(physical_total),
                   mp_obj_new_int_from_ull(physical_free),
                   mp_obj_new_int_from_ull(physical_initial - physical_free),
                   mp_obj_new_int_from_ull(boot->heap_size)};
  return mp_obj_new_tuple(4, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(memory_obj, memory);
static mp_obj_t allocate(mp_obj_t n) {
  mp_int_t pages = mp_obj_get_int(n);
  if (pages <= 0)
    mp_raise_ValueError(MP_ERROR_TEXT("page count must be positive"));
  uint64_t p = alloc_pages(pages);
  if (!p)
    mp_raise_msg(&mp_type_MemoryError,
                 MP_ERROR_TEXT("physical pages exhausted"));
  return mp_obj_new_int_from_ull(p);
}
static MP_DEFINE_CONST_FUN_OBJ_1(allocate_obj, allocate);
static mp_obj_t serial_read(void) {
  return MP_OBJ_NEW_SMALL_INT((in8(0x3fd) & 1) ? in8(0x3f8) : -1);
}
static MP_DEFINE_CONST_FUN_OBJ_0(serial_read_obj, serial_read);
static mp_obj_t key_read(void) { return MP_OBJ_NEW_SMALL_INT(keyboard_read()); }
static MP_DEFINE_CONST_FUN_OBJ_0(key_read_obj, key_read);
static mp_obj_t idle(void) {
  __asm__ volatile("hlt");
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(idle_obj, idle);
static mp_obj_t framebuffer(void) {
  mp_obj_t v[4] = {MP_OBJ_NEW_SMALL_INT(boot->framebuffer ? boot->width : 0),
                   MP_OBJ_NEW_SMALL_INT(boot->height),
                   MP_OBJ_NEW_SMALL_INT(boot->stride),
                   MP_OBJ_NEW_SMALL_INT(boot->pixel_format)};
  return mp_obj_new_tuple(4, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(framebuffer_obj, framebuffer);
static uint32_t color(mp_obj_t obj) {
  uint32_t rgb = mp_obj_get_int_truncated(obj) & 0xffffff;
  if (boot->pixel_format == 0)
    return ((rgb & 255) << 16) | (rgb & 0xff00) | (rgb >> 16);
  return rgb;
}
static void bounds(int x, int y, int w, int h) {
  if (!boot->framebuffer)
    mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("GOP unavailable"));
  if (!framebuffer_bounds(boot, x, y, w, h))
    mp_raise_ValueError(MP_ERROR_TEXT("framebuffer bounds"));
}
static mp_obj_t fill(size_t n, const mp_obj_t *a) {
  (void)n;
  int x = mp_obj_get_int(a[0]), y = mp_obj_get_int(a[1]),
      w = mp_obj_get_int(a[2]), h = mp_obj_get_int(a[3]);
  bounds(x, y, w, h);
  uint32_t c = color(a[4]);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (int j = y; j < y + h; j++)
    for (int i = x; i < x + w; i++)
      fb[j * boot->stride + i] = c;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fill_obj, 5, 5, fill);
static mp_obj_t glyph(size_t n, const mp_obj_t *a) {
  (void)n;
  int x = mp_obj_get_int(a[0]), y = mp_obj_get_int(a[1]);
  mp_buffer_info_t buf;
  mp_get_buffer_raise(a[2], &buf, MP_BUFFER_READ);
  if (buf.len != 8)
    mp_raise_ValueError(MP_ERROR_TEXT("glyph must have eight rows"));
  bounds(x, y, 8, 16);
  uint32_t fg = color(a[3]), bg = color(a[4]);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (int j = 0; j < 16; j++)
    for (int i = 0; i < 8; i++)
      fb[(y + j) * boot->stride + x + i] =
          (((uint8_t *)buf.buf)[j / 2] & (1 << i)) ? fg : bg;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glyph_obj, 5, 5, glyph);
static mp_obj_t scroll(mp_obj_t rows, mp_obj_t background) {
  int r = mp_obj_get_int(rows);
  if (r <= 0 || r > (int)boot->height)
    mp_raise_ValueError(MP_ERROR_TEXT("scroll bounds"));
  bounds(0, 0, boot->width, boot->height);
  volatile uint32_t *fb = (void *)boot->framebuffer;
  for (unsigned y = 0; y < boot->height - r; y++)
    for (unsigned x = 0; x < boot->width; x++)
      fb[y * boot->stride + x] = fb[(y + r) * boot->stride + x];
  uint32_t c = color(background);
  for (unsigned y = boot->height - r; y < boot->height; y++)
    for (unsigned x = 0; x < boot->width; x++)
      fb[y * boot->stride + x] = c;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(scroll_obj, scroll);
static mp_obj_t arm_restart(void) {
  panic_allow_restart();
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(arm_restart_obj, arm_restart);
static mp_obj_t manual_panic(void) {
  panic_manual();
}
static MP_DEFINE_CONST_FUN_OBJ_0(manual_panic_obj, manual_panic);
static mp_obj_t reboot(void) {
  out8(0xcf9, 6);
  panic("platform reset returned");
}
static MP_DEFINE_CONST_FUN_OBJ_0(reboot_obj, reboot);
static mp_obj_t
shutdown(void) { /* QEMU q35 ICH9 PM control register, no general ACPI claim. */
  out8(0x604, 0);
  __asm__ volatile("outw %0,%1" ::"a"((uint16_t)0x2000), "Nd"((uint16_t)0x604));
  mp_raise_msg(&mp_type_RuntimeError,
               MP_ERROR_TEXT("Q35 poweroff unsupported on this platform"));
}
static MP_DEFINE_CONST_FUN_OBJ_0(shutdown_obj, shutdown);
static mp_obj_t vendor(void) {
  uint32_t a, b, c, d;
  __asm__ volatile("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(0));
  char v[12];
  __builtin_memcpy(v, &b, 4);
  __builtin_memcpy(v + 4, &d, 4);
  __builtin_memcpy(v + 8, &c, 4);
  return mp_obj_new_str(v, 12);
}
static MP_DEFINE_CONST_FUN_OBJ_0(vendor_obj, vendor);
static mp_obj_t features(void) {
  uint32_t a, b, c, d;
  __asm__ volatile("cpuid"
                   : "=a"(a), "=b"(b), "=c"(c), "=d"(d)
                   : "a"(1), "c"(0));
  mp_obj_t v[2] = {mp_obj_new_int_from_uint(c), mp_obj_new_int_from_uint(d)};
  return mp_obj_new_tuple(2, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(features_obj, features);
static mp_obj_t in_port(mp_obj_t p) {
  mp_int_t port = mp_obj_get_int(p);
  if (port < 0 || port > 65535)
    mp_raise_ValueError(MP_ERROR_TEXT("port bounds"));
  return MP_OBJ_NEW_SMALL_INT(in8(port));
}
static MP_DEFINE_CONST_FUN_OBJ_1(in_port_obj, in_port);
static mp_obj_t out_port(mp_obj_t p, mp_obj_t v) {
  mp_int_t port = mp_obj_get_int(p), value = mp_obj_get_int(v);
  if (port < 0 || port > 65535 || value < 0 || value > 255)
    mp_raise_ValueError(MP_ERROR_TEXT("port/value bounds"));
  out8(port, value);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(out_port_obj, out_port);
static mp_obj_t interrupt_mask(mp_obj_t enable) {
  if (mp_obj_is_true(enable))
    __asm__ volatile("sti");
  else
    __asm__ volatile("cli");
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(interrupt_mask_obj, interrupt_mask);
static MP_DEFINE_STR_OBJ(version_obj, PYOS_VERSION);
static MP_DEFINE_STR_OBJ(build_type_obj, PYOS_BUILD_TYPE);
/* Development diagnostics: real CPU exceptions, kernel privilege only. */
static mp_obj_t test_fault(mp_obj_t kind) {
  const char *s = mp_obj_str_get_str(kind);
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
    mp_raise_ValueError(MP_ERROR_TEXT("unknown test fault"));
  panic("test fault failed to fault");
}
static MP_DEFINE_CONST_FUN_OBJ_1(test_fault_obj, test_fault);
static mp_obj_t mount(mp_obj_t read, mp_obj_t stat, mp_obj_t open) {
  MP_STATE_PORT(vfs_read) = read;
  MP_STATE_PORT(vfs_stat) = stat;
  MP_STATE_PORT(vfs_open) = open;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mount_obj, mount);
extern uint64_t gc_count, gc_ms, gc_max;
static mp_obj_t gc_stats(void) {
  mp_obj_t a[] = {mp_obj_new_int_from_ull(gc_count),
                  mp_obj_new_int_from_ull(gc_ms),
                  mp_obj_new_int_from_ull(gc_max)};
  return mp_obj_new_tuple(3, a);
}
static MP_DEFINE_CONST_FUN_OBJ_0(gc_stats_obj, gc_stats);
#include "pixels.h"
#include "composite.h"
#include "hardware.h"
#include "process_api.h"
static const mp_rom_map_elem_t globals[] = {
    {MP_ROM_QSTR(MP_QSTR_start_cpu), MP_ROM_PTR(&start_cpu_obj)},
    {MP_ROM_QSTR(MP_QSTR_cpu_info), MP_ROM_PTR(&cpu_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_dispatch), MP_ROM_PTR(&dispatch_obj)},
    {MP_ROM_QSTR(MP_QSTR_pending), MP_ROM_PTR(&pending_obj)},
    {MP_ROM_QSTR(MP_QSTR_request), MP_ROM_PTR(&request_obj)},
    {MP_ROM_QSTR(MP_QSTR_reply), MP_ROM_PTR(&reply_obj)},
    {MP_ROM_QSTR(MP_QSTR_user_ticks), MP_ROM_PTR(&sampled_ticks_obj)},
    {MP_ROM_QSTR(MP_QSTR_process_line), MP_ROM_PTR(&py_line_obj)},
    {MP_ROM_QSTR(MP_QSTR_spawn), MP_ROM_PTR(&py_spawn_obj)},
    {MP_ROM_QSTR(MP_QSTR_processes), MP_ROM_PTR(&py_processes_obj)},
    {MP_ROM_QSTR(MP_QSTR_process_control), MP_ROM_PTR(&py_control_obj)},
    {MP_ROM_QSTR(MP_QSTR_port), MP_ROM_PTR(&hw_port_obj)},
    {MP_ROM_QSTR(MP_QSTR_iomap), MP_ROM_PTR(&hw_iomap_obj)},
    {MP_ROM_QSTR(MP_QSTR_reg), MP_ROM_PTR(&hw_reg_obj)},
    {MP_ROM_QSTR(MP_QSTR_firmware), MP_ROM_PTR(&hw_firmware_obj)},
    {MP_ROM_QSTR(MP_QSTR_fb_read), MP_ROM_PTR(&hw_fb_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_region), MP_ROM_PTR(&hw_region_obj)},
    {MP_ROM_QSTR(MP_QSTR_physical), MP_ROM_PTR(&hw_physical_obj)},
    {MP_ROM_QSTR(MP_QSTR_platform), MP_ROM_PTR(&hw_platform_obj)},
    {MP_ROM_QSTR(MP_QSTR_dma_copy), MP_ROM_PTR(&hw_dma_copy_obj)},
    {MP_ROM_QSTR(MP_QSTR_fence), MP_ROM_PTR(&hw_fence_obj)},
    {MP_ROM_QSTR(MP_QSTR_irqs), MP_ROM_PTR(&hw_irqs_obj)},
    {MP_ROM_QSTR(MP_QSTR_apic), MP_ROM_PTR(&hw_apic_obj)},
    {MP_ROM_QSTR(MP_QSTR_gc_stats), MP_ROM_PTR(&gc_stats_obj)},
    {MP_ROM_QSTR(MP_QSTR_layer), MP_ROM_PTR(&layer_obj)},
    {MP_ROM_QSTR(MP_QSTR_sprite), MP_ROM_PTR(&sprite_obj)},
    {MP_ROM_QSTR(MP_QSTR_ramp), MP_ROM_PTR(&ramp_obj)},
    {MP_ROM_QSTR(MP_QSTR_clock_start), MP_ROM_PTR(&clock_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_pixels), MP_ROM_PTR(&pixels_obj)},
    {MP_ROM_QSTR(MP_QSTR_mask), MP_ROM_PTR(&mask_obj)},
    {MP_ROM_QSTR(MP_QSTR_present), MP_ROM_PTR(&present_obj)},
    {MP_ROM_QSTR(MP_QSTR_input_byte), MP_ROM_PTR(&input_byte_obj)},
    {MP_ROM_QSTR(MP_QSTR_input_info), MP_ROM_PTR(&input_info_obj)},

    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_pyhal)},
    {MP_ROM_QSTR(MP_QSTR_VERSION), MP_ROM_PTR(&version_obj)},
    {MP_ROM_QSTR(MP_QSTR_BUILD_TYPE), MP_ROM_PTR(&build_type_obj)},
    {MP_ROM_QSTR(MP_QSTR_DEBUG_LOGGING), MP_ROM_INT(PYOS_DEBUG_LOGGING)},
    {MP_ROM_QSTR(MP_QSTR_mount), MP_ROM_PTR(&mount_obj)},
    {MP_ROM_QSTR(MP_QSTR__test_fault), MP_ROM_PTR(&test_fault_obj)},
    {MP_ROM_QSTR(MP_QSTR_ticks_ms), MP_ROM_PTR(&ticks_obj)},
    {MP_ROM_QSTR(MP_QSTR_memory), MP_ROM_PTR(&memory_obj)},
    {MP_ROM_QSTR(MP_QSTR_alloc_pages), MP_ROM_PTR(&allocate_obj)},
    {MP_ROM_QSTR(MP_QSTR_serial_read), MP_ROM_PTR(&serial_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_keyboard_read), MP_ROM_PTR(&key_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_idle), MP_ROM_PTR(&idle_obj)},
    {MP_ROM_QSTR(MP_QSTR_framebuffer), MP_ROM_PTR(&framebuffer_obj)},
    {MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&fill_obj)},
    {MP_ROM_QSTR(MP_QSTR_glyph), MP_ROM_PTR(&glyph_obj)},
    {MP_ROM_QSTR(MP_QSTR_scroll), MP_ROM_PTR(&scroll_obj)},
    {MP_ROM_QSTR(MP_QSTR__arm_restart), MP_ROM_PTR(&arm_restart_obj)},
    {MP_ROM_QSTR(MP_QSTR_panic), MP_ROM_PTR(&manual_panic_obj)},
    {MP_ROM_QSTR(MP_QSTR_reboot), MP_ROM_PTR(&reboot_obj)},
    {MP_ROM_QSTR(MP_QSTR_shutdown), MP_ROM_PTR(&shutdown_obj)},
    {MP_ROM_QSTR(MP_QSTR_vendor), MP_ROM_PTR(&vendor_obj)},
    {MP_ROM_QSTR(MP_QSTR_features), MP_ROM_PTR(&features_obj)},
    {MP_ROM_QSTR(MP_QSTR_in8), MP_ROM_PTR(&in_port_obj)},
    {MP_ROM_QSTR(MP_QSTR_out8), MP_ROM_PTR(&out_port_obj)},
    {MP_ROM_QSTR(MP_QSTR_interrupt_mask), MP_ROM_PTR(&interrupt_mask_obj)},
};
static MP_DEFINE_CONST_DICT(globals_dict, globals);
const mp_obj_module_t pyhal_module = {
    .base = {&mp_type_module}, .globals = (mp_obj_dict_t *)&globals_dict};
MP_REGISTER_MODULE(MP_QSTR_pyhal, pyhal_module);
