#include "memory.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
  memory_descriptor m[4] = {{.type = 7, .physical = 0x100000, .pages = 3},
                            {.type = 2, .physical = 0x103000, .pages = 4},
                            {.type = 7, .physical = 0x200000, .pages = 8},
                            {.type = 11, .physical = 0xf0000000, .pages = 256}};
  boot_info b = {.magic = BOOT_MAGIC,
                 .map = (uint64_t)m,
                 .map_size = sizeof(m),
                 .desc_size = sizeof(m[0])};
  pmm_state s;
  assert(pmm_init(&s, &b) == 0);
  assert(s.total == 15 * 4096);
  assert(s.available == 11 * 4096);
  assert(pmm_allocate(&s, 1) == 0x100000);
  assert(pmm_allocate(&s, 2) == 0x101000);
  assert(pmm_allocate(&s, 4) == 0x200000);
  assert(pmm_allocate(&s, 5) == 0);
  assert(pmm_allocate(&s, 0) == 0);
  assert(pmm_allocate(&s, (size_t)-1) == 0);
  assert(s.available == 4 * 4096);
  assert(pmm_allocate(&s, 4) == 0x204000);
  assert(s.available == 0);
  assert(pmm_release(&s, 0x200001, 4) < 0);
  assert(pmm_release(&s, 0x201000, 3) < 0);
  assert(pmm_release(&s, 0x200000, 3) < 0);
  assert(pmm_release(&s, 0x200000, 5) < 0);
  assert(pmm_release(&s, 0x200000, (size_t)-1) < 0);
  assert(s.available == 0);
  assert(!pmm_release(&s, 0x200000, 4));
  assert(pmm_release(&s, 0x200000, 4) < 0);
  assert(s.available == 4 * 4096);
  assert(!pmm_release(&s, 0x204000, 4));
  assert(pmm_allocate(&s, 8) == 0x200000);
  b.pack = 0x200017; b.pack_size = 512;
  assert(pmm_init(&s, &b) < 0);
  b.pack_size = 0;
  b.heap = 0x200000;
  b.heap_size = 4096;
  assert(pmm_init(&s, &b) < 0);
  b.heap_size = 0;
  b.framebuffer = 0x200000;
  b.framebuffer_size = 4096;
  assert(pmm_init(&s, &b) < 0);
  b.framebuffer_size = 0;
  b.desc_size = 8;
  assert(pmm_init(&s, &b) < 0);
  b.desc_size = sizeof(m[0]);
  m[2].physical = 0x100000;
  assert(pmm_init(&s, &b) < 0);
  m[2].physical = 0x200001;
  assert(pmm_init(&s, &b) < 0);
  m[2].physical = 0x200000;
  m[2].pages = UINT64_MAX;
  assert(pmm_init(&s, &b) < 0);
  b.framebuffer = 0xe0000000;
  b.width = 640;
  b.height = 480;
  b.stride = 672;
  b.framebuffer_size = 672 * 480 * 4;
  assert(framebuffer_bounds(&b, 0, 0, 640, 480));
  assert(framebuffer_bounds(&b, 639, 479, 1, 1));
  assert(!framebuffer_bounds(&b, -1, 0, 1, 1));
  assert(!framebuffer_bounds(&b, 640, 0, 1, 1));
  assert(!framebuffer_bounds(&b, 639, 0, 2, 1));
  b.pixel_format = 2;
  assert(!framebuffer_bounds(&b, 0, 0, 1, 1));
  puts("Native tests passed: ABI, map, allocator, reservations, framebuffer "
       "bounds");
  return 0;
}
