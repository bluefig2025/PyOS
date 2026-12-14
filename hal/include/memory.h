#pragma once
#include "boot.h"
#define PMM_REGIONS 256
typedef struct {
  uint64_t next, end;
} pmm_region;
typedef struct {
  pmm_region regions[PMM_REGIONS];
  unsigned count;
  uint64_t total, available, initial;
} pmm_state;
int pmm_init(pmm_state *, const boot_info *);
uint64_t pmm_allocate(pmm_state *, size_t);
int framebuffer_bounds(const boot_info *, int, int, int, int);
