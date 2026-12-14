/* PyOS UEFI loader. No firmware calls survive the handoff. */
#include "boot.h"
#include <efi.h>
#include <efilib.h>
#include <elf.h>
static void out(unsigned short p, unsigned char v) {
  __asm__ volatile("outb %0,%1" ::"a"(v), "Nd"(p));
}
static unsigned char in(unsigned short p) {
  unsigned char v;
  __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(p));
  return v;
}
static void logline(char *s) {
  while (*s) {
    while (!(in(0x3fd) & 32)) {
    }
    out(0x3f8, *s++);
  }
}
static void hex(uint64_t value) {
  char s[19] = "0x0000000000000000";
  for (int i = 17; i >= 2; i--) {
    s[i] = "0123456789abcdef"[value & 15];
    value >>= 4;
  }
  logline(s);
}
static void check(EFI_STATUS s, char *what) {
  if (EFI_ERROR(s)) {
    logline(what);
    logline(" FAILED status=");
    hex(s);
    logline("\r\n");
    for (;;)
      __asm__ volatile("cli; hlt");
  }
}
static EFI_PHYSICAL_ADDRESS pages(EFI_BOOT_SERVICES *bs, UINTN n) {
  EFI_PHYSICAL_ADDRESS p = 0xffffffff;
  check(uefi_call_wrapper(bs->AllocatePages, 4, AllocateMaxAddress,
                          EfiLoaderData, n, &p),
        "AllocatePages");
  SetMem((void *)p, n * 4096, 0);
  return p;
}
EFI_STATUS efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *st) {
  InitializeLib(image, st);
  out(0x3f9, 0);
  out(0x3fb, 0x80);
  out(0x3f8, 1);
  out(0x3f9, 0);
  out(0x3fb, 3);
  out(0x3fa, 0xc7);
  out(0x3fc, 0xb);
  logline("PyOS UEFI bootstrap\r\n");
  EFI_BOOT_SERVICES *bs = st->BootServices;
  EFI_LOADED_IMAGE *loaded;
  EFI_FILE_IO_INTERFACE *fs;
  EFI_FILE_HANDLE root, file;
  EFI_GUID li = LOADED_IMAGE_PROTOCOL,
           sf = EFI_SIMPLE_FILE_SYSTEM_PROTOCOL_GUID;
  check(uefi_call_wrapper(bs->HandleProtocol, 3, image, &li, (void **)&loaded),
        "LoadedImage");
  check(uefi_call_wrapper(bs->HandleProtocol, 3, loaded->DeviceHandle, &sf,
                          (void **)&fs),
        "Filesystem");
  check(uefi_call_wrapper(fs->OpenVolume, 2, fs, &root), "OpenVolume");
  check(uefi_call_wrapper(root->Open, 5, root, &file, L"\\kernel.elf",
                          EFI_FILE_MODE_READ, 0),
        "Open kernel");
  Elf64_Ehdr eh;
  UINTN size = sizeof(eh);
  check(uefi_call_wrapper(file->Read, 3, file, &size, &eh), "Read ELF");
  if (size != sizeof(eh) || eh.e_ident[0] != 0x7f || eh.e_ident[1] != 'E' ||
      eh.e_ident[2] != 'L' || eh.e_ident[3] != 'F' ||
      eh.e_ident[EI_CLASS] != ELFCLASS64 ||
      eh.e_ident[EI_DATA] != ELFDATA2LSB || eh.e_type != ET_EXEC ||
      eh.e_machine != EM_X86_64 || eh.e_phentsize != sizeof(Elf64_Phdr) ||
      !eh.e_phnum || eh.e_phnum > 32)
    check(EFI_LOAD_ERROR, "ELF header");
  Elf64_Phdr ph[32];
  size = eh.e_phnum * sizeof(*ph);
  check(uefi_call_wrapper(file->SetPosition, 2, file, eh.e_phoff), "Seek");
  check(uefi_call_wrapper(file->Read, 3, file, &size, ph), "Program headers");
  if (size != eh.e_phnum * sizeof(*ph))
    check(EFI_LOAD_ERROR, "Truncated program headers");
  uint64_t lo = ~0ULL, hi = 0;
  for (unsigned i = 0; i < eh.e_phnum; i++)
    if (ph[i].p_type == PT_LOAD) {
      if (ph[i].p_filesz > ph[i].p_memsz || ph[i].p_paddr < 0x4000000 ||
          ph[i].p_paddr >= 0x8000000 ||
          ph[i].p_memsz > 0x8000000 - ph[i].p_paddr)
        check(EFI_LOAD_ERROR, "ELF bounds");
      if (ph[i].p_paddr < lo)
        lo = ph[i].p_paddr;
      if (ph[i].p_paddr + ph[i].p_memsz > hi)
        hi = ph[i].p_paddr + ph[i].p_memsz;
    }
  if (lo == ~0ULL || eh.e_entry < lo || eh.e_entry >= hi)
    check(EFI_LOAD_ERROR, "ELF entry");
  lo &= ~4095ULL;
  hi = (hi + 4095) & ~4095ULL;
  EFI_PHYSICAL_ADDRESS addr = lo;
  check(uefi_call_wrapper(bs->AllocatePages, 4, AllocateAddress, EfiLoaderData,
                          (hi - lo) / 4096, &addr),
        "Kernel pages");
  SetMem((void *)lo, hi - lo, 0);
  for (unsigned i = 0; i < eh.e_phnum; i++)
    if (ph[i].p_type == PT_LOAD) {
      size = ph[i].p_filesz;
      check(uefi_call_wrapper(file->SetPosition, 2, file, ph[i].p_offset),
            "Seek segment");
      check(
          uefi_call_wrapper(file->Read, 3, file, &size, (void *)ph[i].p_paddr),
          "Read segment");
      if (size != ph[i].p_filesz)
        check(EFI_LOAD_ERROR, "Truncated segment");
    }
  uefi_call_wrapper(file->Close, 1, file);
  uefi_call_wrapper(root->Close, 1, root);
  boot_info *b = (void *)pages(bs, 1);
  b->magic = BOOT_MAGIC;
  b->heap_size = 16 * 1024 * 1024;
  b->heap = pages(bs, b->heap_size / 4096);
  b->stack_size = 1024 * 1024;
  b->stack = pages(bs, b->stack_size / 4096);
  EFI_GUID gg = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
  EFI_GRAPHICS_OUTPUT_PROTOCOL *gop;
  if (!EFI_ERROR(
          uefi_call_wrapper(bs->LocateProtocol, 3, &gg, 0, (void **)&gop)) &&
      gop->Mode->Info->PixelFormat < 2) {
    b->framebuffer = gop->Mode->FrameBufferBase;
    b->framebuffer_size = gop->Mode->FrameBufferSize;
    b->width = gop->Mode->Info->HorizontalResolution;
    b->height = gop->Mode->Info->VerticalResolution;
    b->stride = gop->Mode->Info->PixelsPerScanLine;
    b->pixel_format = gop->Mode->Info->PixelFormat;
    if (b->framebuffer + b->framebuffer_size > 0x100000000ULL)
      b->framebuffer = 0;
  } else
    logline("WARNING: GOP unavailable, serial only\r\n");
  UINTN capacity = 128 * 1024, key, ds;
  UINT32 dv;
  b->map = pages(bs, capacity / 4096);
  EFI_STATUS status = EFI_INVALID_PARAMETER;
  for (unsigned retry = 0; retry < 8; retry++) {
    size = capacity;
    check(uefi_call_wrapper(bs->GetMemoryMap, 5, &size, (void *)b->map, &key,
                            &ds, &dv),
          "Memory map");
    b->map_size = size;
    b->desc_size = ds;
    status = uefi_call_wrapper(bs->ExitBootServices, 2, image, key);
    if (!EFI_ERROR(status))
      break;
  }
  check(status, "ExitBootServices");
  __asm__ volatile("cli; cld");
  logline("Boot services terminated\r\n");
  /* Switch from Microsoft EFI ABI to SysV kernel ABI on a private stack. */
  uint64_t top = b->stack + b->stack_size;
  __asm__ volatile(
      "mov %0,%%rsp; and $-16,%%rsp; xor %%rbp,%%rbp; mov %1,%%rdi; call *%2" ::
          "r"(top),
      "r"(b), "r"(eh.e_entry)
      : "memory");
  __builtin_unreachable();
}
