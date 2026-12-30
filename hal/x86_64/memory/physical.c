#include "memory.h"
#include <string.h>
/* Only EfiConventionalMemory is made available. Loader and firmware pages
 * remain reserved, so bootstrap, GC heap, stack, tables and map cannot overlap.
 */
int pmm_init(pmm_state *s, const boot_info *b) {
  memset(s, 0, sizeof(*s));
  if (b->magic != BOOT_MAGIC || b->desc_size < sizeof(memory_descriptor) ||
      b->map_size % b->desc_size)
    return -1;
  for (uint64_t off = 0; off < b->map_size; off += b->desc_size) {
    const memory_descriptor *d = (const void *)(b->map + off);
    if (d->physical % 4096 || d->pages > (UINT64_MAX - d->physical) / 4096)
      return -1;
    uint64_t end = d->physical + d->pages * 4096;
    if ((d->type >= 1 && d->type <= 7) || d->type == 9 || d->type == 10)
      s->total += d->pages * 4096;
    if (d->type != 7 || !d->pages || d->physical < 0x100000 ||
        end > 0x100000000ULL)
      continue;
    /* Defensive exclusions even for a malformed map labelling these usable. */
    uint64_t starts[5] = {b->heap, b->stack, b->map, b->framebuffer, b->pack};
    uint64_t sizes[5] = {b->heap_size, b->stack_size, b->map_size,
                         b->framebuffer_size,b->pack_size};
    for (unsigned i = 0; i < 5; i++)
      if (sizes[i] && d->physical < starts[i] + sizes[i] && end > starts[i])
        return -1;
    for (unsigned i = 0; i < s->count; i++)
      if (d->physical < s->regions[i].end && end > s->regions[i].start)
        return -1;
    if (s->count == PMM_REGIONS)
      return -1;
    s->regions[s->count++] = (pmm_region){d->physical, end, d->physical / 4096};
    s->available += d->pages * 4096;
  }
  s->initial = s->available;
  return 0;
}
static unsigned frame(pmm_state *s, size_t page) {
  return (s->frames[page / 4] >> ((page % 4) * 2)) & 3;
}
static void mark(pmm_state *s, size_t page, unsigned value) {
  unsigned shift = (page % 4) * 2;
  uint8_t *v = &s->frames[page / 4];
  *v = (*v & ~(3U << shift)) | (value << shift);
}
uint64_t pmm_allocate(pmm_state *s, size_t count) {
  if (!count || count > s->available / 4096)
    return 0;
  for (unsigned i = 0; i < s->count; i++) {
    // Avoid rescanning every committed page during a run of large mappings.
    size_t start = s->regions[i].first_free, end = s->regions[i].end / 4096;
    for (size_t p = start; p + count <= end;) {
      size_t j = 0;
      while (j < count && !frame(s, p + j))
        j++;
      if (j == count) {
        for (j = 0; j < count; j++)
          mark(s, p + j, j ? 2 : 1);
        if (p == start || count == 1)
          s->regions[i].first_free = p + count;
        s->available -= 4096 * count;
        return 4096 * p;
      }
      p += j + 1;
    }
    if (count == 1)
      s->regions[i].first_free = end;
  }
  return 0;
}
int pmm_release(pmm_state *s, uint64_t addr, size_t count) {
  size_t limit = 1u << 20, p = addr / 4096;
  if (!count || addr % 4096 || p >= limit || count > limit - p ||
      frame(s, p) != 1)
    return -1;
  for (size_t j = 1; j < count; j++)
    if (frame(s, p + j) != 2)
      return -1;
  if (p + count < limit && frame(s, p + count) == 2)
    return -1;
  for (size_t j = 0; j < count; j++)
    mark(s, p + j, 0);
  for (unsigned i = 0; i < s->count; ++i) {
    pmm_region *region = &s->regions[i];
    if (region->start <= addr && addr < region->end && p < region->first_free)
      region->first_free = p;
  }
  s->available += count * 4096;
  return 0;
}
int framebuffer_bounds(const boot_info *b, int x, int y, int w, int h) {
  if (!b->framebuffer || b->stride < b->width || b->pixel_format > 1 || x < 0 ||
      y < 0 || w < 0 || h < 0)
    return 0;
  if ((unsigned)x >= b->width || (unsigned)y >= b->height ||
      (unsigned)w > b->width - x || (unsigned)h > b->height - y)
    return 0;
  return ((uint64_t)y + h) * b->stride * 4 <= b->framebuffer_size;
}
