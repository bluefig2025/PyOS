
// Privileged bridges. Physical addresses are identity mapped on the initial
// CPU.
static uint8_t arena[2 << 20] __attribute__((aligned(4096)));
static struct {
  uint64_t base, end;
} mappings[96];
static int nmaps;

static void invalid_hw(void) { invalid("invalid hardware range"); }
static uint64_t positive(Obj value) {
  long n = number(value);
  if (n < 0)
    invalid_hw();
  return n;
}
static Obj hw_platform(size_t nargs, Obj const *args) {

  Obj v[] = {unsigned_integer(boot->rsdp), unsigned_integer((uintptr_t)arena),
             integer(sizeof arena), unsigned_integer(boot->framebuffer),
             unsigned_integer(boot->framebuffer_size)};
  return tuple(5, v);
}
METHOD(hw_platform, 0, 0)
static Obj hw_region(size_t nargs, Obj const *args) {
  Obj index = args[0];

  uint64_t i = positive(index);
  if (i >= boot->map_size / boot->desc_size)
    return Py_None;
  memory_descriptor *d = (void *)(boot->map + i * boot->desc_size);
  Obj values[] = {unsigned_integer(d->type), unsigned_integer(d->physical),
                  unsigned_integer(d->pages * 4096)};
  return tuple(3, values);
}
METHOD(hw_region, 1, 1)
static Obj hw_firmware(size_t nargs, Obj const *args) {
  Obj base = args[0];
  Obj size = args[1];

  uint64_t a = positive(base), n = positive(size);
  if (!a || !n || n > 1048576 || a + n > 0x100000000ULL)
    invalid_hw();
  for (uint64_t off = 0; off < boot->map_size; off += boot->desc_size) {
    memory_descriptor *d = (void *)(boot->map + off);
    if ((d->type == 9 || d->type == 10 || d->type == 6 || d->type == 4) &&
        a >= d->physical && a + n <= d->physical + d->pages * 4096)
      return bytestring((void *)a, n);
  }
  invalid_hw();
  return Py_None;
}
METHOD(hw_firmware, 2, 2)
static Obj hw_iomap(size_t nargs, Obj const *args) {
  Obj base = args[0];
  Obj size = args[1];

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
METHOD(hw_iomap, 2, 2)
// The current kernel maps the low 4 GiB and explicit MMIO windows 1:1.
// Never accept arbitrary Python object addresses or unmapped high addresses.
static Obj hw_physical(size_t nargs, Obj const *args) {
  Obj address = args[0];
  Obj length = args[1];

  uint64_t a = positive(address), n = positive(length);
  if (!a || !n || a + n < a)
    invalid_hw();
  if (a + n <= 0x100000000ULL)
    return address;
  for (int i = 0; i < nmaps; i++)
    if (a >= mappings[i].base && a + n <= mappings[i].end)
      return address;
  invalid_hw();
  return Py_None;
}
METHOD(hw_physical, 2, 2)
static Obj hw_reg(size_t n, const Obj *v) {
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
    value = PyLong_AsUnsignedLongLong(v[2]);
    if (PyErr_Occurred())
      fail();
    if (w < 8 && value >= (1ULL << (8 * w)))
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
  return n == 3 ? Py_None : unsigned_integer(value);
}
METHOD(hw_reg, 2, 3)
static Obj hw_port(size_t n, const Obj *v) {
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
    return Py_None;
  }
  if (w == 4)
    __asm__ volatile("inl %1,%0" : "=a"(r) : "d"((uint16_t)p));
  else if (w == 2) {
    uint16_t t;
    __asm__ volatile("inw %1,%0" : "=a"(t) : "d"((uint16_t)p));
    r = t;
  } else
    r = in8(p);
  return unsigned_integer(r);
}
METHOD(hw_port, 2, 3)
// Transfer one bounded PIO data phase into a new, private bytes object.
static Obj hw_ide_read(size_t nargs, const Obj *v) {
  uint64_t port = positive(v[0]), size = positive(v[1]);
  if ((port != 0x170 && port != 0x1f0) || !size || size > 65536 || (size & 1))
    invalid_hw();
  Obj data = bytestring(NULL, size);
  char *dest = PyBytes_AS_STRING(data);
  size_t words = size / 2;
  __asm__ volatile("cld; rep insw"
                   : "+D"(dest), "+c"(words)
                   : "d"((uint16_t)port)
                   : "memory", "cc");
  return data;
}
METHOD(hw_ide_read, 2, 2)
static Obj hw_dma_copy(size_t nargs, Obj const *args) {
  Obj addr = args[0];
  Obj data = args[1];

  uint64_t a = positive(addr), off = a - (uintptr_t)arena;
  if (off >= sizeof arena)
    invalid_hw();
  if (PyLong_Check(data)) {
    uint64_t n = positive(data);
    if (n > sizeof arena - off)
      invalid_hw();
    return bytestring(arena + off, n);
  }
  Span buf;
  span(data, &buf, 0);
  if (buf.len > sizeof arena - off)
    invalid_hw();
  memcpy(arena + off, buf.buf, buf.len);
  return Py_None;
}
METHOD(hw_dma_copy, 2, 2)
static Obj hw_fence(size_t nargs, Obj const *args) {

  __asm__ volatile("mfence" ::: "memory");
  return Py_None;
}
METHOD(hw_fence, 0, 0)
static Obj hw_irqs(size_t nargs, Obj const *args) {
  Obj vec = args[0];

  uint64_t v = positive(vec);
  if (v > 255)
    invalid_hw();
  return unsigned_integer(irq_stats[v]);
}
METHOD(hw_irqs, 1, 1)
static Obj hw_apic(size_t nargs, Obj const *args) {
  Obj base = args[0];

  // The BSP retains its active LAPIC across a warm restart. Reinstall
  // routing once per kernel after the ACPI table has been revalidated.
  static int configured;
  if (positive(base) != 0xfee00000 || configured)
    invalid_hw();
  uint32_t lo, hi;
  __asm__ volatile("rdmsr" : "=a"(lo), "=d"(hi) : "c"(0x1b));
  if (hi || (lo & 0xfffffc00) != 0xfee00800)
    invalid_hw();
  hw_iomap(2, (Obj[]){base, integer(4096)});
  __asm__ volatile("cli" ::: "memory");
  out8(0x21, 255);
  out8(0xa1, 255);
  configured = 1;
  local_apic = (void *)0xfee00000UL;
  local_apic[0x80 / 4] = 0;
  local_apic[0x350 / 4] = 1 << 16;
  local_apic[0xf0 / 4] = 0x1ff;
  __asm__ volatile("sti" ::: "memory");
  return Py_None;
}
METHOD(hw_apic, 1, 1)
static Obj hw_fb_read(size_t nargs, Obj const *args) {
  Obj offset = args[0];
  Obj count = args[1];

  uint64_t start = positive(offset), n = positive(count);
  if (!boot->framebuffer || start > boot->framebuffer_size || n > (4 << 20))
    invalid_hw();
  if (n > boot->framebuffer_size - start)
    n = boot->framebuffer_size - start;
  return bytestring((void *)(boot->framebuffer + start), n);
}
METHOD(hw_fb_read, 2, 2)
