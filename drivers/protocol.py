"""Ring 3 block protocol worker. Never receives a physical address or DMA data."""

from uapi import rpc


def identify(ident):
    def field(i, n=2):
        return int.from_bytes(ident[i:i+n], "little")

    if len(ident) != 512 or not field(166) & 1024:
        raise OSError("ATA LBA48 required")
    flags = field(212)
    sector = field(234, 4) * 2 if flags & 0xD000 == 0x5000 else 512
    capacity = field(200, 8)
    if capacity >= 1 << 48:
        raise ValueError("ATA capacity")
    physical = sector << (flags & 15) if flags & 0xE000 == 0x6000 else sector
    return capacity, sector, physical, bool(field(0) & 128)


def fis(op, lba, count):
    data = bytearray(20)
    data[:3] = bytes((0x27, 0x80, {0: 0x25, 1: 0x35, 2: 0xEC, 4: 0xEA}[op]))
    if op in (0, 1):
        data[4:7] = (lba & 0xFFFFFF).to_bytes(3, "little")
        data[7] = 64
        data[8:11] = (lba >> 24).to_bytes(3, "little")
        data[12:14] = count.to_bytes(2, "little")
    return bytes(data)


def virtio(op, lba, sector):
    number = lba * sector // 512
    return op.to_bytes(4, "little") + bytes(4) + number.to_bytes(8, "little") + b"\xff"


def geometry(features, size, block):
    sector = block if features & 64 else 512
    if sector not in (512, 1024, 2048, 4096):
        raise ValueError("sector size")
    return size * 512 // sector, sector, bool(features & 32)


def main():
    handlers = {"identify": identify, "fis": fis, "virtio": virtio, "geometry": geometry}
    result = None
    while True:
        op, args = rpc("event", result)
        try:
            result = True, handlers[op](*args)
        except Exception as e:
            result = False, str(e)
