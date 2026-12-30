#pragma once
#include "boot.h"
#define PMM_REGIONS 256
typedef struct {
  uint64_t start, end, first_free;
} pmm_region;
typedef struct {
  pmm_region regions[PMM_REGIONS];
  unsigned count;
  // Two bits per frame below 4 GiB: free, allocation head, continuation.
  uint8_t frames[1 << 18];
  uint64_t total, available, initial;
} pmm_state;
int pmm_init(pmm_state *, const boot_info *);
uint64_t pmm_allocate(pmm_state *, size_t);
int pmm_release(pmm_state *, uint64_t, size_t);
int framebuffer_bounds(const boot_info *, int, int, int, int);
