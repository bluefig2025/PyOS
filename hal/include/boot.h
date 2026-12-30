#pragma once
#include <stddef.h>
#include <stdint.h>
enum {
  VERBOSE = 1,
  SAFE_GOP = 2,
  TEXT = 4,
  SINGLE = 8,
  NO_AUTO = 16,
  PROBE = 32,
  NO_USB = 64,
  PROTECT = 128,
  MIN_RAM = 256,
  FULL_RAM = 512,
  INSTALL = 1024,
  USB_BOOT = 2048,
  HOST_RESET = 4096,
  NO_TOUCH = 131072,
  NO_POWER_BUTTON = 262144,
  PAD_BASIC = 524288
};
#define BOOT_MAGIC 0x50594f53424f4f54ULL
typedef struct {
  uint64_t magic, map, map_size, desc_size;
  uint64_t framebuffer, framebuffer_size;
  uint32_t width, height, stride, pixel_format;
  uint64_t heap, heap_size, stack, stack_size;
  uint64_t text_only, rsdp;
  uint16_t year;
  uint8_t month, day, hour, minute, second, optical;
  uint64_t trampoline, pack, pack_size;
  uint32_t flags, revision;
  char params[192], identity[160];
  uint16_t firmware[48];
  uint32_t fw_revision, tsc_10ms;
  char product[64], board[64];

} boot_info;
typedef struct {
  uint32_t type, pad;
  uint64_t physical, virtual_address, pages, attributes;
} memory_descriptor;
_Static_assert(sizeof(boot_info) == 736, "boot ABI");
_Static_assert(sizeof(memory_descriptor) == 40, "UEFI descriptor prefix");
