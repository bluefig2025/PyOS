#pragma once
#include <stddef.h>
#include <stdint.h>
#define BOOT_MAGIC 0x50594f53424f4f54ULL
typedef struct {
  uint64_t magic, map, map_size, desc_size;
  uint64_t framebuffer, framebuffer_size;
  uint32_t width, height, stride, pixel_format;
  uint64_t heap, heap_size, stack, stack_size;
  uint64_t text_only, rsdp;
  uint16_t year;
  uint8_t month, day, hour, minute, second, reserved;
  uint64_t trampoline, pack, pack_size;
} boot_info;
typedef struct {
  uint32_t type, pad;
  uint64_t physical, virtual_address, pages, attributes;
} memory_descriptor;
_Static_assert(sizeof(boot_info) == 144, "boot ABI");
_Static_assert(sizeof(memory_descriptor) == 40, "UEFI descriptor prefix");
