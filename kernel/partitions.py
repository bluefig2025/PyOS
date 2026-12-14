"""Bounded primary MBR and mirrored GPT parsing."""

from kernel.binary import u


def crc_entry(x):
    for _ in range(8):
        x = (x >> 1) ^ (0xEDB88320 if x & 1 else 0)
    return x


CRC = [crc_entry(i) for i in range(256)]


def crc32(data):
    value = 0xFFFFFFFF
    for b in data:
        value = CRC[(value ^ b) & 255] ^ (value >> 8)
    return value ^ 0xFFFFFFFF


def guid(b):
    return "%08x-%04x-%04x-" % (u(b, 0), u(b, 4, 2), u(b, 6, 2)) + "".join(
        ("%02x" % v) + ("-" if i == 1 else "") for i, v in enumerate(b[8:16])
    )


def gpt(d, lba, backup):
    h = bytearray(d.read_blocks(lba))
    size = u(h, 12)
    if h[:8] != b"EFI PART" or not 92 <= size <= d.sector or u(h, 8) != 65536:
        raise ValueError("GPT header")
    crc = u(h, 16)
    h[16:20] = bytes(4)
    if crc32(h[:size]) != crc or u(h, 24, 8) != lba or u(h, 32, 8) != backup:
        raise ValueError("GPT header CRC or LBA")
    lo, hi = u(h, 40, 8), u(h, 48, 8)
    start, n, width = u(h, 72, 8), u(h, 80), u(h, 84)
    if not 1 <= n <= 1024 or not 128 <= width <= 1024 or width & (width - 1):
        raise ValueError("GPT entry geometry")
    sectors = (n * width + d.sector - 1) // d.sector
    if not 2 + sectors <= lo <= hi < d.count - 1 - sectors:
        raise ValueError("GPT usable range")
    if not (2 <= start <= lo - sectors if lba == 1 else hi < start <= lba - sectors):
        raise ValueError("GPT array bounds")
    data = d.read_blocks(start, sectors)[: n * width]
    if crc32(data) != u(h, 88):
        raise ValueError("GPT array CRC")
    return lo, hi, width, guid(h[56:72]), data


def parse(d):
    b = d.read_blocks(0)
    result = []
    if b[510:512] != b"\x55\xaa":
        return result
    if b[82:90] == b"FAT32   " and u(b, 11, 2) == d.sector:
        d.table = "volume"
        return result

    def add(index, start, end, kind):
        if start <= 0 or end < start or end >= d.count:
            raise ValueError("partition bounds")
        if any(p.start <= end and start < p.start + p.count for p in result):
            raise ValueError("partition overlap")
        part = d.partition(index, start, end - start + 1)
        part.kind = kind
        part.label = ""
        part.uid = ""
        part.attrs = 0
        result.append(part)
        return part

    m = [b[i : i + 16] for i in range(446, 510, 16)]
    if any(e[4] == 238 for e in m):
        if not any(e[4] == 238 and u(e, 8) == 1 and u(e, 12) == min(0xFFFFFFFF, d.count - 1) for e in m):
            raise ValueError("protective MBR")
        d.table = "GPT"
        primary = gpt(d, 1, d.count - 1)
        if primary != gpt(d, d.count - 1, 1):
            raise ValueError("GPT mirror mismatch")
        lo, hi, width, d.uid, data = primary
        for i in range(0, len(data), width):
            e = data[i : i + width]
            if e[:16] == bytes(16):
                continue
            start, end = u(e, 32, 8), u(e, 40, 8)
            if not lo <= start <= end <= hi:
                raise ValueError("GPT partition range")
            p = add(i // width + 1, start, end, guid(e))
            p.uid, p.attrs = guid(e[16:32]), u(e, 48, 8)
            if p.attrs & (1 << 60):
                p.readonly = True
            for j in range(56, 128, 2):
                v = u(e, j, 2)
                if not v:
                    break
                p.label += chr(v) if 32 <= v < 127 else "?"
    else:
        d.table = "MBR"
        for i, e in enumerate(m):
            if not e[4]:
                continue
            if e[0] not in (0, 128) or e[4] in (5, 15, 133):
                raise ValueError("unsupported MBR entry")
            add(i + 1, u(e, 8), u(e, 8) + u(e, 12) - 1, "%02x" % e[4])
    return result
