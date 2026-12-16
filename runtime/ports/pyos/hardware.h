#include "py/objint.h"
// Privileged bridges. Physical addresses are identity mapped on the initial
// CPU.
static uint8_t arena[2 << 20] __attribute__((aligned(4096)));
static struct {
  uint64_t base, end;
} mappings[96];
static int nmaps;

static void invalid_hw(void) {
  mp_raise_ValueError(MP_ERROR_TEXT("invalid hardware range"));
}
static uint64_t positive(mp_obj_t value) {
  mp_int_t n = mp_obj_get_int(value);
  if (n < 0)
    invalid_hw();
  return n;
}
static mp_obj_t hw_platform(void) {
  mp_obj_t v[] = {mp_obj_new_int_from_ull(boot->rsdp),
                  mp_obj_new_int_from_ull((uintptr_t)arena),
                  mp_obj_new_int(sizeof arena),
                  mp_obj_new_int_from_ull(boot->framebuffer),
                  mp_obj_new_int_from_ull(boot->framebuffer_size)};
  return mp_obj_new_tuple(5, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(hw_platform_obj, hw_platform);
static mp_obj_t hw_region(mp_obj_t index) {
  uint64_t i = positive(index);
  if (i >= boot->map_size / boot->desc_size)
    return mp_const_none;
  memory_descriptor *d = (void *)(boot->map + i * boot->desc_size);
  mp_obj_t values[] = {mp_obj_new_int_from_uint(d->type),
                       mp_obj_new_int_from_ull(d->physical),
                       mp_obj_new_int_from_ull(d->pages * 4096)};
  return mp_obj_new_tuple(3, values);
}
static MP_DEFINE_CONST_FUN_OBJ_1(hw_region_obj, hw_region);
static mp_obj_t hw_firmware(mp_obj_t base, mp_obj_t size) {
  uint64_t a = positive(base), n = positive(size);
  if (!a || !n || n > 1048576 || a + n > 0x100000000ULL)
    invalid_hw();
  for (uint64_t off = 0; off < boot->map_size; off += boot->desc_size) {
    memory_descriptor *d = (void *)(boot->map + off);
    if ((d->type == 9 || d->type == 10 || d->type == 6 || d->type == 4) &&
        a >= d->physical && a + n <= d->physical + d->pages * 4096)
      return mp_obj_new_bytes((void *)a, n);
  }
  invalid_hw();
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(hw_firmware_obj, hw_firmware);
static mp_obj_t hw_iomap(mp_obj_t base, mp_obj_t size) {
  uint64_t a = positive(base), n = positive(size);
  if (a < 0x100000 || n == 0 || n > (256ULL << 20) || a + n > (128ULL << 39))
    invalid_hw();
  for (int i = 0; i < nmaps; i++)
    if (a >= mappings[i].base && a + n <= mappings[i].end)
      return base;
  if (nmaps >= 96)
    invalid_hw();
  for (uint64_t off = 0; off < boot->map_size; off += boot->desc_size) {
    memory_descriptor *d = (void *)(boot->map + off);
    if (d->type > 0 && d->type <= 10 && a < d->physical + d->pages * 4096 &&
        a + n > d->physical)
      invalid_hw();
  }
  if (!map_io(a, n))
    invalid_hw();
  mappings[nmaps].base = a;
  mappings[nmaps++].end = a + n;
  return base;
}
static MP_DEFINE_CONST_FUN_OBJ_2(hw_iomap_obj, hw_iomap);
// The current kernel maps the low 4 GiB and explicit MMIO windows 1:1.
// Never accept arbitrary Python object addresses or unmapped high addresses.
static mp_obj_t hw_physical(mp_obj_t address, mp_obj_t length) {
  uint64_t a = positive(address), n = positive(length);
  if (!a || !n || a + n < a)
    invalid_hw();
  if (a + n <= 0x100000000ULL)
    return address;
  for (int i = 0; i < nmaps; i++)
    if (a >= mappings[i].base && a + n <= mappings[i].end)
      return address;
  invalid_hw();
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(hw_physical_obj, hw_physical);
static mp_obj_t hw_reg(size_t n, const mp_obj_t *v) {
  uint64_t a = positive(v[0]), w = positive(v[1]);
  if ((w != 1 && w != 2 && w != 4 && w != 8) || a % w)
    invalid_hw();
  int i = 0;
  for (; i < nmaps; i++)
    if (a >= mappings[i].base && a + w <= mappings[i].end)
      break;
  if (i == nmaps)
    invalid_hw();
  uint64_t value = 0;
  if (n == 3) {
    if (!mp_obj_is_int(v[2]) || mp_obj_int_sign(v[2]) < 0)
      invalid_hw();
    if (mp_obj_is_small_int(v[2])) {
      value = positive(v[2]);
      if (w < 8 && value >= (1ULL << (8 * w)))
        invalid_hw();
    } else if (!mp_obj_int_to_bytes_impl(v[2], false, w, (byte *)&value))
      invalid_hw();
  }
#define ACCESS(t)                                                              \
  do {                                                                         \
    if (n == 3)                                                                \
      *(volatile t *)a = value;                                                \
    else                                                                       \
      value = *(volatile t *)a;                                                \
  } while (0)
  if (w == 1)
    ACCESS(uint8_t);
  else if (w == 2)
    ACCESS(uint16_t);
  else if (w == 4)
    ACCESS(uint32_t);
  else
    ACCESS(uint64_t);
#undef ACCESS
  return n == 3 ? mp_const_none : mp_obj_new_int_from_ull(value);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(hw_reg_obj, 2, 3, hw_reg);
static mp_obj_t hw_port(size_t n, const mp_obj_t *v) {
  uint64_t p = positive(v[0]), w = positive(v[1]),
           x = n == 3 ? positive(v[2]) : 0;
  if ((w != 1 && w != 2 && w != 4) || p + w > 65536 || x >= (1ULL << (w * 8)))
    invalid_hw();
  uint32_t r = x;
  if (n == 3) {
    __asm__ volatile("" ::: "memory");
    if (w == 4)
      __asm__ volatile("outl %0,%1" ::"a"(r), "d"((uint16_t)p));
    else if (w == 2)
      __asm__ volatile("outw %0,%1" ::"a"((uint16_t)r), "d"((uint16_t)p));
    else
      out8(p, r);
    return mp_const_none;
  }
  if (w == 4)
    __asm__ volatile("inl %1,%0" : "=a"(r) : "d"((uint16_t)p));
  else if (w == 2) {
    uint16_t t;
    __asm__ volatile("inw %1,%0" : "=a"(t) : "d"((uint16_t)p));
    r = t;
  } else
    r = in8(p);
  return mp_obj_new_int_from_uint(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(hw_port_obj, 2, 3, hw_port);
static mp_obj_t hw_dma_copy(mp_obj_t addr, mp_obj_t data) {
  uint64_t a = positive(addr), off = a - (uintptr_t)arena;
  if (off >= sizeof arena)
    invalid_hw();
  if (mp_obj_is_int(data)) {
    uint64_t n = positive(data);
    if (n > sizeof arena - off)
      invalid_hw();
    return mp_obj_new_bytes(arena + off, n);
  }
  mp_buffer_info_t buf;
  mp_get_buffer_raise(data, &buf, MP_BUFFER_READ);
  if (buf.len > sizeof arena - off)
    invalid_hw();
  memcpy(arena + off, buf.buf, buf.len);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(hw_dma_copy_obj, hw_dma_copy);
static mp_obj_t hw_fence(void) {
  __asm__ volatile("mfence" ::: "memory");
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(hw_fence_obj, hw_fence);
static mp_obj_t hw_irqs(mp_obj_t vec) {
  uint64_t v = positive(vec);
  if (v > 255)
    invalid_hw();
  return mp_obj_new_int_from_ull(irq_stats[v]);
}
static MP_DEFINE_CONST_FUN_OBJ_1(hw_irqs_obj, hw_irqs);
static mp_obj_t hw_apic(mp_obj_t base) {
  // The BSP retains its active LAPIC across a warm restart. Reinstall
  // routing once per kernel after the ACPI table has been revalidated.
  static int configured;
  if (positive(base) != 0xfee00000 || configured)
    invalid_hw();
  uint32_t lo, hi;
  __asm__ volatile("rdmsr" : "=a"(lo), "=d"(hi) : "c"(0x1b));
  if (hi || (lo & 0xfffffc00) != 0xfee00800)
    invalid_hw();
  hw_iomap(base, MP_OBJ_NEW_SMALL_INT(4096));
  __asm__ volatile("cli" ::: "memory");
  out8(0x21, 255);
  out8(0xa1, 255);
  configured = 1;
  local_apic = (void *)0xfee00000UL;
  local_apic[0x80 / 4] = 0;
  local_apic[0x350 / 4] = 1 << 16;
  local_apic[0xf0 / 4] = 0x1ff;
  __asm__ volatile("sti" ::: "memory");
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(hw_apic_obj, hw_apic);
static mp_obj_t hw_fb_read(mp_obj_t offset, mp_obj_t count) {
  uint64_t start = positive(offset), n = positive(count);
  if (!boot->framebuffer || start > boot->framebuffer_size || n > (4 << 20))
    invalid_hw();
  if (n > boot->framebuffer_size - start)
    n = boot->framebuffer_size - start;
  return mp_obj_new_bytes((void *)(boot->framebuffer + start), n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(hw_fb_read_obj, hw_fb_read);
