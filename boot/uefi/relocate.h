/* The kernel is statically linked. Only symbol-free relative relocations are
 * permitted. Never interpret an address in the file as a firmware pointer. */
static int contains_range(UINT64 start, UINT64 length, UINT64 at, UINT64 size) {
  return at >= start && size <= length && at - start <= length - size;
}

static int in_segment(const Elf64_Phdr *ph, unsigned count, UINT64 at,
                      UINT64 size, unsigned flags) {
  for (unsigned i = 0; i < count; i++)
    if (ph[i].p_type == PT_LOAD && (ph[i].p_flags & flags) == flags &&
        contains_range(ph[i].p_vaddr, ph[i].p_filesz, at, size))
      return 1;
  return 0;
}

static int relocate_kernel(const Elf64_Phdr *ph, unsigned count,
                           UINT64 lo, UINT64 hi, UINT64 base) {
  const Elf64_Phdr *dynamic = NULL;
  for (unsigned i = 0; i < count; i++)
    if (ph[i].p_type == PT_DYNAMIC) {
      if (dynamic)
        return 0;
      dynamic = &ph[i];
    }
  // Older PyOS kernels work only at their original address.
  if (!dynamic)
    return base == lo;
  if (dynamic->p_filesz % sizeof(Elf64_Dyn) || dynamic->p_filesz > 65536 ||
      !in_segment(ph, count, dynamic->p_vaddr, dynamic->p_filesz, PF_R))
    return 0;
  const Elf64_Dyn *d = (const void *)(base + (dynamic->p_vaddr - lo));
  UINT64 table = 0, size = 0, ent = 0, flags = 0;
  UINTN n = dynamic->p_filesz / sizeof(*d), i;
  for (i = 0; i < n && d[i].d_tag != DT_NULL; ++i) {
    switch (d[i].d_tag) {
    case DT_RELA: table = d[i].d_un.d_ptr; break;
    case DT_RELASZ: size = d[i].d_un.d_val; break;
    case DT_RELAENT: ent = d[i].d_un.d_val; break;
    case DT_FLAGS_1: flags = d[i].d_un.d_val; break;
    case DT_NEEDED:
    case DT_REL:
    case DT_RELR:
    case DT_JMPREL:
    case DT_TEXTREL:
      return 0;
    }
  }
  if (i == n || !(flags & DF_1_PIE) || !size || ent != sizeof(Elf64_Rela) ||
      size % ent || !in_segment(ph, count, table, size, PF_R))
    return 0;
  const Elf64_Rela *rel = (const void *)(base + (table - lo));
  for (i = 0; i < size / ent; ++i) {
    UINT64 dest = rel[i].r_offset, value = rel[i].r_addend;
    if (rel[i].r_info != R_X86_64_RELATIVE || value < lo || value >= hi ||
        !in_segment(ph, count, dest, 8, PF_W) ||
        (dest < table + size && dest + 8 > table))
      return 0;
    // The AP trampoline includes an unaligned movabs immediate.
    value = base + (value - lo);
    __builtin_memcpy((void *)(base + (dest - lo)), &value, sizeof(value));
  }
  return 1;
}
