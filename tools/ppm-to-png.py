"""Losslessly encode QMP's local PPM screenshot as PNG, using the standard library."""
import pathlib
import struct
import sys
import zlib

source = pathlib.Path(sys.argv[1])
data = source.read_bytes()
header = data.split(b"\n", 3)
assert header[0] == b"P6" and header[2] == b"255"
width, height = map(int, header[1].split())
pixels = header[3]
assert len(pixels) == width * height * 3


def chunk(kind, content):
    return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))


raw = b"".join(b"\0" + pixels[row * width * 3:(row + 1) * width * 3] for row in range(height))
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
source.with_suffix(".png").write_bytes(png)
