/* Firmware raw-media reader. Accept only a matching PyOS ISO directory.
 * Keep the exact packed layout expected by the existing partial reader. */
static UINT32 le32(const UINT8 *p) {
  return p[0] | ((UINT32)p[1] << 8) | ((UINT32)p[2] << 16) |
         ((UINT32)p[3] << 24);
}
static int blocks(EFI_BLOCK_IO *io, UINT64 offset, UINTN length, void *dest) {
  UINTN bs = io->Media->BlockSize;
  UINT64 first = offset / bs;
  if (offset % bs || length % bs || !length || first > io->Media->LastBlock ||
      length / bs - 1 > io->Media->LastBlock - first)
    return 0;
  return !EFI_ERROR(uefi_call_wrapper(io->ReadBlocks, 5, io, io->Media->MediaId,
                                      first, length, dest));
}

// Both paths share the same allocation, low-memory guard and pack layout.
static int load_archive(EFI_BOOT_SERVICES *bs, boot_info *b, UINT8 *buf,
                        UINTN length, EFI_FILE_HANDLE file, EFI_BLOCK_IO *io,
                        UINT64 blob) {
  if (!length || length > (768UL << 20))
    return 0;
  UINTN front = (b->pack_size + 4095) & ~4095UL;
  UINTN np = (front + length + 4095) / 4096;
  EFI_PHYSICAL_ADDRESS base = 0xffffffff;
  if (EFI_ERROR(uefi_call_wrapper(bs->AllocatePages, 4, AllocateMaxAddress,
                                  EfiLoaderData, np, &base))) {
    logline("RAM boot: archive allocation failed\r\n");
    return 0;
  }
  UINTN cap = 65536, key, ds;
  UINT32 dv;
  UINT64 free = 0;
  if (!EFI_ERROR(uefi_call_wrapper(bs->GetMemoryMap, 5, &cap, (void *)buf, &key,
                                   &ds, &dv)) &&
      ds >= 40)
    for (UINTN i = 0; i + ds <= cap; i += ds) {
      EFI_MEMORY_DESCRIPTOR *d = (void *)(buf + i);
      if (d->Type == EfiConventionalMemory && d->PhysicalStart >= 0x100000 &&
          d->PhysicalStart + d->NumberOfPages * 4096ULL <= 0x100000000ULL)
        free += d->NumberOfPages;
    }
  if (free < (1024UL << 8)) {
    logline("RAM boot: under 1 GiB runtime reserve\r\n");
    goto fail;
  }
  UINT8 *data = (void *)(base + front);
  for (UINTN i = 0; i < b->pack_size; i++)
    (data - b->pack_size)[i] = ((UINT8 *)b->pack)[i];
  for (UINTN off = 0; off < length; off += 1048576) {
    UINTN n = length - off > 1048576 ? 1048576 : length - off;
    if (console_live && !(off % (64UL << 20)))
      Print(L"PyOS [07] %d / %d MiB\r\n", (int)(off >> 20),
            (int)((length + 1048575) >> 20));
    UINTN got = n;
    if (file ? (EFI_ERROR(uefi_call_wrapper(file->Read, 3, file, &got,
                                            data + off)) || got != n)
             : !blocks(io, blob * 2048 + off, (n + 2047) & ~2047UL, data + off)) {
      logline("RAM boot: firmware read failed\r\n");
      goto fail;
    }
  }
  b->pack = (UINTN)data - b->pack_size;
  b->pack_size += length;
  b->optical = 0;
  logline("RAM boot: complete archive bytes=");
  hex(length);
  logline("\r\n");
  return 1;
fail:
  uefi_call_wrapper(bs->FreePages, 2, base, np);
  return 0;
}

static int preload_disk(EFI_BOOT_SERVICES *bs, boot_info *b, EFI_BLOCK_IO *io,
                        UINT8 *buf) {
  EFI_BLOCK_IO_MEDIA *m = io->Media;
  if (!m || !m->MediaPresent || m->LogicalPartition || m->IoAlign > 4096 ||
      (m->BlockSize != 512 && m->BlockSize != 1024 && m->BlockSize != 2048))
    return 0;
  if (!blocks(io, 32768, 2048, buf) || CompareMem(buf, "\001CD001\001", 7) ||
      CompareMem(buf + 40, "PYOS_", 5) || buf[128] || buf[129] != 8)
    return 0;
  UINT64 volume = le32(buf + 80), root = le32(buf + 158);
  UINTN dir = le32(buf + 166);
  if (!root || !dir || dir > 65536 || root + (dir + 2047) / 2048 > volume ||
      !blocks(io, root * 2048, (dir + 2047) & ~2047UL, buf))
    return 0;
  UINT64 blob = 0, idx = 0;
  UINTN length = 0, index_size = 0;
  for (UINTN pos = 0; pos < dir;) {
    UINT8 *r = buf + pos;
    if (!*r) {
      pos = (pos + 2048) & ~2047UL;
      continue;
    }
    if (*r < 34 || pos + *r > dir || r[32] > *r - 33)
      return 0;
    if (!r[1] && !(r[25] & 0x82) && !r[26] && !r[27] &&
        (r[32] == 8 || (r[32] == 10 && r[41] == ';' && r[42] == '1'))) {
      if (!CompareMem(r + 33, "APPS.BIN", 8)) {
        blob = le32(r + 2);
        length = le32(r + 10);
      }
      if (!CompareMem(r + 33, "APPS.IDX", 8)) {
        idx = le32(r + 2);
        index_size = le32(r + 10);
      }
    }
    pos += *r;
  }
  if (!idx || !blob || !length || length > (768UL << 20) ||
      index_size != b->pack_size + 8 ||
      idx + (index_size + 2047) / 2048 > volume ||
      blob + (length + 2047) / 2048 > volume)
    return 0;
  for (UINTN off = 0; off < index_size; off += 65536) {
    UINTN n = index_size - off > 65536 ? 65536 : index_size - off;
    UINTN skip = off ? 0 : 8;
    if (!blocks(io, idx * 2048 + off, (n + 2047) & ~2047UL, buf) ||
        (!off && le32(buf) != b->pack_size) ||
        CompareMem(buf + skip, (void *)(b->pack + off + skip - 8), n - skip))
      return 0;
  }
  return load_archive(bs, b, buf, length, NULL, io, blob);
}

static int preload(EFI_BOOT_SERVICES *bs, boot_info *b, EFI_FILE_HANDLE root) {
  EFI_GUID protocol = EFI_BLOCK_IO_PROTOCOL_GUID;
  EFI_HANDLE *handles;
  UINTN count;
  if (!b->optical || !b->pack_size)
    return 0;
  UINT8 *scratch = (void *)pages(bs, 16);
  // ISO-mode USB writers place APPS.BIN next to APPS.IDX on the boot
  // filesystem. In that case, never scan unrelated firmware block devices.
  EFI_FILE_HANDLE file;
  EFI_STATUS opened = uefi_call_wrapper(root->Open, 5, root, &file,
                                         L"\\APPS.BIN", EFI_FILE_MODE_READ, 0);
  if (!EFI_ERROR(opened)) {
    progress(L"[07] Reading APPS.BIN from the boot filesystem");
    logline("RAM boot: filesystem APPS.BIN\r\n");
    EFI_FILE_INFO *info = LibFileInfo(file);
    int ok = info && !(info->Attribute & EFI_FILE_DIRECTORY) &&
             load_archive(bs, b, scratch, info->FileSize, file, NULL, 0);
    if (info)
      uefi_call_wrapper(bs->FreePool, 1, info);
    uefi_call_wrapper(file->Close, 1, file);
    uefi_call_wrapper(bs->FreePages, 2, (UINTN)scratch, 16);
    return ok;
  }
  if (opened != EFI_NOT_FOUND ||
      EFI_ERROR(uefi_call_wrapper(bs->LocateHandleBuffer, 5, ByProtocol,
                                  &protocol, 0, &count, &handles))) {
    uefi_call_wrapper(bs->FreePages, 2, (UINTN)scratch, 16);
    return 0;
  }
  progress(L"[07] Finding the raw ISO archive");
  int ok = 0;
  for (UINTN i = 0; i < count && !ok; i++) {
    EFI_BLOCK_IO *io;
    if (!EFI_ERROR(uefi_call_wrapper(bs->HandleProtocol, 3, handles[i],
                                     &protocol, (void **)&io)))
      ok = preload_disk(bs, b, io, scratch);
  }
  uefi_call_wrapper(bs->FreePages, 2, (UINTN)scratch, 16);
  uefi_call_wrapper(bs->FreePool, 1, handles);
  return ok;
}
