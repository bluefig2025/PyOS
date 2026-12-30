/* PyOS UEFI loader. No firmware calls survive the handoff. */
#include "boot.h"
#include <efi.h>
#include <efilib.h>
#include <elf.h>
#include <cpuid.h>
// Only copy the product strings (SMBIOS types 1 and 2, field 5).
// Serial numbers and UUIDs are deliberately excluded.
static void read_product(EFI_BOOT_SERVICES *bs, UINT8 type, char *name) {
  EFI_GUID guid = {0x03583ff6, 0xcb36, 0x4940,
                   {0x94, 0x7e, 0xb9, 0xb3, 0x9f, 0x4a, 0xfa, 0xf7}};
  struct smbios {
    void *add, *update, *remove;
    EFI_STATUS(EFIAPI *next)(void *, UINT16 *, UINT8 *, UINT8 **, EFI_HANDLE *);
  } *protocol;
  UINT16 handle = 0xfffe;
  UINT8 *record = NULL;
  if (EFI_ERROR(uefi_call_wrapper(bs->LocateProtocol, 3, &guid, NULL,
                                  (void **)&protocol)) ||
      EFI_ERROR(uefi_call_wrapper(protocol->next, 5, protocol, &handle, &type,
                                  &record, NULL)) ||
      !record || record[1] < 6 || !record[5])
    return;
  UINT8 *s = record + record[1];
  for (unsigned index = 1, off = 0; off < 512 && s[off]; ++index) {
    unsigned len = 0;
    while (off + len < 512 && s[off + len])
      ++len;
    if (off + len == 512)
      return;
    if (index == record[5]) {
      for (unsigned i = 0; i < len && i < 63; ++i)
        name[i] = s[off+i] >= 32 && s[off+i] < 127 ? s[off+i] : '?';
      return;
    }
    off += len + 1;
  }
}
static UINT64 read_tsc(void) {
  UINT32 a, d;
  __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d) :: "memory");
  return ((UINT64)d << 32) | a;
}

// Keep a reference interval even when the PIT and CPUID.15H are absent.
// No firmware timer services remain available after ExitBootServices.
static UINT32 measure_tsc(EFI_BOOT_SERVICES *bs) {
  UINT32 best = 0;
  for (unsigned i = 0; i < 3; ++i) {
    UINT64 start = read_tsc();
    if (EFI_ERROR(uefi_call_wrapper(bs->Stall, 1, 10000)))
      break;
    UINT64 elapsed = read_tsc() - start;
    if (elapsed >= 100000 && elapsed <= 100000000 && (!best || elapsed < best))
      best = elapsed;
  }
  return best;
}
static int virtual_machine, console_live;
static void progress(CHAR16 *message) {
  if (console_live)
    Print(L"PyOS %s\r\n", message);
}
static void out(unsigned short p, unsigned char v) {
  __asm__ volatile("outb %0,%1" ::"a"(v), "Nd"(p));
}
static unsigned char in(unsigned short p) {
  unsigned char v;
  __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(p));
  return v;
}
static void logline(char *s) {
  if (!virtual_machine)
    return;
  while (*s) {
    unsigned limit = 100000;
    while (!(in(0x3fd) & 32) && --limit) {
    }
    if (!limit || in(0x3fd) == 255)
      return;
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
    if (console_live)
      Print(L"\r\nPyOS stopped at %a\r\nUEFI %r (0x%lx)\r\n"
            L"Photograph this screen before powering off.\r\n", what, s, s);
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
  // Use the firmware calling convention. Allocated pages may still contain
  // the previous boot's data after a Q35 reset.
  uefi_call_wrapper(bs->SetMem, 3, (void *)p, n * 4096, 0);
  return p;
}
// QEMU fw_cfg file directory uses big-endian entries. Ignore unknown firmware.
static void select_cfg(uint16_t key) {
  __asm__ volatile("outw %0,%1" ::"a"(key), "Nd"((uint16_t)0x510));
}
static unsigned cfg_word(unsigned n) {
  unsigned v = 0;
  while (n--)
    v = (v << 8) | in(0x511);
  return v;
}
static int classic;
#include "menu.h"
#include "preload.h"
#include "relocate.h"
static void options(boot_info *b, unsigned *w, unsigned *h) {
  select_cfg(0);
  if (cfg_word(4) != 0x51454d55)
    return;
  select_cfg(0x19);
  unsigned count = cfg_word(4);
  for (unsigned i = 0; i < count && i < 1024; i++) {
    unsigned size = cfg_word(4), key = cfg_word(2);
    cfg_word(2);
    char name[56];
    for (int j = 0; j < 56; j++)
      name[j] = in(0x511);
    if (size < 6 || size > 215 || CompareMem(name, "opt/pyos", 9))
      continue;
    select_cfg(key);
    unsigned mode = in(0x511);
    automated = 1;
    menu_request = mode == 'M';
    // Boot modes exposed through pyhal.input_info()[3]. Only the host's
    // explicit R mode requests a root desktop. Ordinary media boot as before.
    b->text_only = mode == 'R' ? 3 : mode == 'L' ? 2 : mode == 'T';
    classic = mode == 'C';
    unsigned x = 0, y = 0, sep = 0;
    while (--size) {
      unsigned c = in(0x511);
      if (!c)
        break;
      if (c == 'W' && !x && !sep) {
        host_reset = 1;
        continue;
      }
      if (c == ' ') {
        unsigned n = 0;
        while (--size && n < sizeof(params) - 1) {
          c = in(0x511);
          if (!c)
            break;
          params[n++] = c;
        }
        params[n] = 0;
        break;
      }
      if (c == 'x')
        sep = 1;
      else if (c < '0' || c > '9')
        return;
      else if (sep)
        y = y * 10 + c - '0';
      else
        x = x * 10 + c - '0';
    }
    if (x >= 800 && y >= 600) {
      *w = x;
      *h = y;
    }
    return;
  }
}
static void choose_mode(EFI_BOOT_SERVICES *bs, EFI_GRAPHICS_OUTPUT_PROTOCOL *g,
                        unsigned w, unsigned h) {
  unsigned modes[][2] = {{w, h},      {1024, 768}, {800, 600},
                         {1280, 800}, {1280, 720}, {1920, 1080}};
  for (unsigned j = 0; j < 6; j++)
    for (UINT32 i = 0; i < g->Mode->MaxMode; i++) {
      EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *info;
      UINTN size;
      if (EFI_ERROR(uefi_call_wrapper(g->QueryMode, 4, g, i, &size, &info)))
        continue;
      int ok = info->PixelFormat < 2 &&
               info->HorizontalResolution == modes[j][0] &&
               info->VerticalResolution == modes[j][1];
      uefi_call_wrapper(bs->FreePool, 1, info);
      if (ok && (g->Mode->Mode == i ||
                 !EFI_ERROR(uefi_call_wrapper(g->SetMode, 2, g, i))))
        return;
    }
}
EFI_STATUS efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *st) {
  // Replace the firmware splash before touching disks, emulated ports or ELF.
  if (st->ConOut) {
    uefi_call_wrapper(st->ConOut->ClearScreen, 1, st->ConOut);
    uefi_call_wrapper(st->ConOut->OutputString, 2, st->ConOut,
                      L"PyOS 26.0 [01] UEFI entry\r\n");
    console_live = 1;
  }
  InitializeLib(image, st);
  EFI_BOOT_SERVICES *bs = st->BootServices;
  uefi_call_wrapper(bs->SetWatchdogTimer, 4, 0, 0, 0, NULL);
  unsigned eax, ebx, ecx, edx;
  __cpuid(1, eax, ebx, ecx, edx);
  virtual_machine = !!(ecx & (1u << 31));
  if (virtual_machine) {
    out(0x3f9, 0);
    out(0x3fb, 0x80);
    out(0x3f8, 1);
    out(0x3f9, 0);
    out(0x3fb, 3);
    out(0x3fa, 0xc7);
    out(0x3fc, 0xb);
    logline("PyOS UEFI bootstrap\r\n");
  }
  progress(L"[02] Opening the boot volume");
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
  // Keep the menu independent of fixed-address kernel allocation and reads.
  boot_info initial = {0}, *b = &initial;
  UINTN size;
  int usb_boot = 0;
  progress(L"[03] Reading boot configuration");
  {
    EFI_GUID dp = EFI_DEVICE_PATH_PROTOCOL_GUID;
    EFI_DEVICE_PATH *node;
    if (!EFI_ERROR(uefi_call_wrapper(bs->HandleProtocol, 3,
                                     loaded->DeviceHandle, &dp,
                                     (void **)&node))) {
      for (unsigned i = 0; i < 64 && !IsDevicePathEnd(node); i++) {
        if (DevicePathNodeLength(node) < sizeof(*node))
          break;
        if (DevicePathType(node) == MESSAGING_DEVICE_PATH &&
            (node->SubType == MSG_USB_DP || node->SubType == MSG_USB_CLASS_DP ||
             node->SubType == MSG_USB_WWID_DP)) {
          usb_boot = 1;
          logline("PyOS UEFI USB boot\r\n");
          break;
        }
        node = NextDevicePathNode(node);
      }
    }
  }
  unsigned w = 1024, h = 768;
  if (virtual_machine)
    options(b, &w, &h);
  b->revision = st->Hdr.Revision;
  b->fw_revision = st->FirmwareRevision;
  if (st->FirmwareVendor)
    for (unsigned i = 0; i < 47 && st->FirmwareVendor[i]; i++)
      b->firmware[i] = st->FirmwareVendor[i];
  if (!EFI_ERROR(uefi_call_wrapper(root->Open, 5, root, &file, L"\\BUILD.TXT",
                                   EFI_FILE_MODE_READ, 0))) {
    size = sizeof(b->identity) - 1;
    if (EFI_ERROR(uefi_call_wrapper(file->Read, 3, file, &size, b->identity)))
      b->identity[0] = 0;
    uefi_call_wrapper(file->Close, 1, file);
  }
  int graphical = 1;
  for (unsigned i = 0; i < sizeof(b->identity) - 22; i++)
    if (!CompareMem(b->identity + i, "PYOS_PROFILE=core", 17) ||
        !CompareMem(b->identity + i, "PYOS_PROFILE=minimal", 20))
      graphical = 0;
  logline("Loader: boot configuration read\r\n");
  read_product(bs, 1, b->product);
  read_product(bs, 2, b->board);
  int extracted = 0;
  if (usb_boot && graphical &&
      !EFI_ERROR(uefi_call_wrapper(root->Open, 5, root, &file, L"\\APPS.BIN",
                                   EFI_FILE_MODE_READ, 0))) {
    extracted = 1;
    uefi_call_wrapper(file->Close, 1, file);
  }
  menu(st, b, graphical, usb_boot, extracted);
  if (console_live && (!automated || menu_request))
    Print(L"\r\n\r\n");
  if (usb_boot)
    b->flags |= USB_BOOT;
  if (b->flags & VERBOSE)
    logline(b->identity);
  progress(L"[04] Opening kernel.elf");
  check(uefi_call_wrapper(root->Open, 5, root, &file, L"\\kernel.elf",
                          EFI_FILE_MODE_READ, 0),
        "Open kernel");
  Elf64_Ehdr eh;
  size = sizeof(eh);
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
      if (ph[i].p_vaddr != ph[i].p_paddr || ph[i].p_align > 4096 ||
          ph[i].p_filesz > ph[i].p_memsz || ph[i].p_paddr < 0x4000000 ||
          ph[i].p_paddr >= 0x8000000 ||
          ph[i].p_memsz > 0x8000000 - ph[i].p_paddr)
        check(EFI_LOAD_ERROR, "ELF bounds");
      if (ph[i].p_paddr < lo)
        lo = ph[i].p_paddr;
      if (ph[i].p_paddr + ph[i].p_memsz > hi)
        hi = ph[i].p_paddr + ph[i].p_memsz;
    }
  if (lo == ~0ULL || !in_segment(ph, eh.e_phnum, eh.e_entry, 1, PF_X))
    check(EFI_LOAD_ERROR, "ELF entry");
  lo &= ~4095ULL;
  hi = (hi + 4095) & ~4095ULL;
  progress(L"[05] Allocating and reading kernel segments");
  EFI_PHYSICAL_ADDRESS addr = lo;
  UINTN kernel_pages = (hi - lo) / 4096;
  EFI_STATUS allocation = uefi_call_wrapper(bs->AllocatePages, 4, AllocateAddress,
                                            EfiLoaderCode, kernel_pages, &addr);
  if (allocation == EFI_NOT_FOUND || allocation == EFI_OUT_OF_RESOURCES) {
    progress(L"[05] Preferred range busy. Finding alternate kernel memory");
    addr = 0xffffffff;
    allocation = uefi_call_wrapper(bs->AllocatePages, 4, AllocateMaxAddress,
                                   EfiLoaderCode, kernel_pages, &addr);
  }
  check(allocation, "Kernel pages below 4 GiB");
  logline("Kernel physical base: ");
  hex(addr);
  logline("\r\n");
  if (console_live)
    Print(L"PyOS [05] Kernel base 0x%lx (%d pages)\r\n", addr, (int)kernel_pages);
  uefi_call_wrapper(bs->SetMem, 3, (void *)addr, hi - lo, 0);
  for (unsigned i = 0; i < eh.e_phnum; i++)
    if (ph[i].p_type == PT_LOAD) {
      check(uefi_call_wrapper(file->SetPosition, 2, file, ph[i].p_offset),
            "Seek segment");
      // Keep firmware transfers bounded even for the large frozen runtime.
      for (UINTN off = 0; off < ph[i].p_filesz; off += size) {
        UINTN left = ph[i].p_filesz - off;
        size = left > 1048576 ? 1048576 : left;
        check(uefi_call_wrapper(file->Read, 3, file, &size,
                                (void *)(addr + (ph[i].p_paddr - lo) + off)),
              "Read segment");
        if (!size || size > left)
          check(EFI_LOAD_ERROR, "Truncated segment");
      }
    }
  uefi_call_wrapper(file->Close, 1, file);
  if (!relocate_kernel(ph, eh.e_phnum, lo, hi, addr))
    check(EFI_LOAD_ERROR, "Kernel relocation (check kernel.elf version)");
  eh.e_entry = addr + (eh.e_entry - lo);
  if (addr != lo)
    progress(L"[05] Kernel relocated");
  b = (void *)pages(bs, 1);
  *b = initial;
  b->magic = BOOT_MAGIC;
  // Reserve one SIPI vector below the VGA hole before ExitBootServices.
  EFI_PHYSICAL_ADDRESS low = 0x9ffff;
  b->trampoline = 0;
  if (!EFI_ERROR(uefi_call_wrapper(bs->AllocatePages, 4, AllocateMaxAddress,
                                   EfiLoaderData, 1, &low)) &&
      low >= 0x1000)
    b->trampoline = low;
  EFI_TIME now;
  b->year = 0;
  if (!EFI_ERROR(
          uefi_call_wrapper(st->RuntimeServices->GetTime, 2, &now, NULL))) {
    b->year = now.Year;
    b->month = now.Month;
    b->day = now.Day;
    b->hour = now.Hour;
    b->minute = now.Minute;
    b->second = now.Second;
  }
  EFI_GUID acpi2 = ACPI_20_TABLE_GUID, acpi1 = ACPI_TABLE_GUID;
  for (UINTN i = 0; i < st->NumberOfTableEntries; i++) {
    EFI_CONFIGURATION_TABLE *entry = &st->ConfigurationTable[i];
    if (!CompareGuid(&entry->VendorGuid, &acpi2)) {
      b->rsdp = (UINTN)entry->VendorTable;
      break;
    }
    if (!CompareGuid(&entry->VendorGuid, &acpi1))
      b->rsdp = (UINTN)entry->VendorTable;
  }
  b->heap_size = 64 * 1024 * 1024;
  b->heap = pages(bs, b->heap_size / 4096);
  b->stack_size = 1024 * 1024;
  b->stack = pages(bs, b->stack_size / 4096);
  logline("Loader: kernel mapped\r\n");
  progress(L"[06] Reading the application index");
  if (b->flags & SAFE_GOP) {
    w = 800;
    h = 600;
  }
  if (b->flags & MIN_RAM)
    classic = 1;
  b->pack = b->pack_size = 0;
  b->optical = 0;
  if (!classic) {
    EFI_STATUS opened = uefi_call_wrapper(root->Open, 5, root, &file,
                                          L"\\apps.idx", EFI_FILE_MODE_READ, 0);
    if (!EFI_ERROR(opened))
      b->optical = usb_boot ? 2 : 1;
    else
      opened = uefi_call_wrapper(root->Open, 5, root, &file, L"\\apps.pack",
                                 EFI_FILE_MODE_READ, 0);
    if (!EFI_ERROR(opened)) {
      uint64_t bytes;
      size = sizeof(bytes);
      check(uefi_call_wrapper(file->Read, 3, file, &size, &bytes),
            "Read app size");
      if (size != sizeof(bytes) || bytes < 8 || bytes > 768 * 1024 * 1024)
        check(EFI_LOAD_ERROR, "App bundle size");
      EFI_PHYSICAL_ADDRESS dest = 0xffffffff;
      if (EFI_ERROR(uefi_call_wrapper(bs->AllocatePages, 4, AllocateMaxAddress,
                                      EfiLoaderData, (bytes + 4095) / 4096,
                                      &dest))) {
        logline("Low memory, skipping application bundle\r\n");
      } else {
        b->pack = dest;
        for (UINTN off = 0; off < bytes; off += size) {
          size = bytes - off;
          if (size > 1048576)
            size = 1048576;
          check(uefi_call_wrapper(file->Read, 3, file, &size,
                                  (void *)(b->pack + off)),
                "Read apps");
          if (!size)
            check(EFI_LOAD_ERROR, "Short app bundle");
        }
        b->pack_size = bytes;
        logline(b->optical ? "PyOS ISO application index loaded\r\n"
                           : "PyOS application libraries loaded\r\n");
      }
      uefi_call_wrapper(file->Close, 1, file);
    }
  }
  if (b->flags & FULL_RAM)
    progress(L"[07] Loading the system into RAM");
  if ((b->flags & FULL_RAM) && !preload(bs, b, root)) {
    logline("RAM boot unavailable. Using minimal RAM console.\r\n");
    Print(L"RAM boot unavailable. Using minimal RAM console.\r\n");
    b->flags = (b->flags & ~FULL_RAM) | MIN_RAM | TEXT;
    b->pack = b->pack_size = b->optical = 0;
    b->text_only = 1;
  }
  uefi_call_wrapper(root->Close, 1, root);
  progress(L"[08] Preparing graphics");
  EFI_GUID gg = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
  EFI_GRAPHICS_OUTPUT_PROTOCOL *gop;

  gop = NULL;
  if (!EFI_ERROR(uefi_call_wrapper(bs->LocateProtocol, 3, &gg, 0,
                                   (void **)&gop)) && gop && gop->Mode)
    choose_mode(bs, gop, w, h);
  if (gop && gop->Mode && gop->Mode->Info && gop->Mode->Info->PixelFormat < 2) {
    b->framebuffer = gop->Mode->FrameBufferBase;
    b->framebuffer_size = gop->Mode->FrameBufferSize;
    b->width = gop->Mode->Info->HorizontalResolution;
    b->height = gop->Mode->Info->VerticalResolution;
    b->stride = gop->Mode->Info->PixelsPerScanLine;
    b->pixel_format = gop->Mode->Info->PixelFormat;
    if (b->framebuffer >= (128ULL << 39) ||
        b->framebuffer_size > (128ULL << 39) - b->framebuffer ||
        b->framebuffer_size > (256ULL << 20) || !b->width || !b->height ||
        b->stride < b->width || b->stride > 16384 || b->height > 8192 ||
        (uint64_t)b->stride * b->height * 4 > b->framebuffer_size)
      b->framebuffer = 0;
  } else
    logline("WARNING: GOP unavailable, serial only\r\n");
  progress(L"[09] Preparing PyKernel handoff");
  b->tsc_10ms = measure_tsc(bs);
  UINTN capacity = 128 * 1024, key, ds;
  UINT32 dv;
  b->map = pages(bs, capacity / 4096);
  EFI_STATUS status = EFI_INVALID_PARAMETER;
  for (unsigned retry = 0; retry < 8; retry++) {
    size = capacity;
    status = uefi_call_wrapper(bs->GetMemoryMap, 5, &size, (void *)b->map, &key,
                               &ds, &dv);
    if (status == EFI_BUFFER_TOO_SMALL && size <= (4UL << 20)) {
      capacity = (size + 16384 + 4095) & ~4095UL;
      b->map = pages(bs, capacity / 4096);
      continue;
    }
    check(status, "Memory map");
    if (ds < sizeof(memory_descriptor) || !size || size % ds)
      check(EFI_LOAD_ERROR, "Invalid memory descriptors");
    b->map_size = size;
    b->desc_size = ds;
    // After even a failed first exit, only memory services are safe to use.
    console_live = 0;
    status = uefi_call_wrapper(bs->ExitBootServices, 2, image, key);
    if (status != EFI_INVALID_PARAMETER)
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
