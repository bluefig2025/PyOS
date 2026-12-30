"""Store symbol offsets so traces work at any physical load address."""

from pathlib import Path
import struct
import subprocess
import sys

elf, target = map(Path, sys.argv[1:])
lines = subprocess.check_output(["nm", "-n", "-S", "--defined-only", elf], text=True)
base = next(int(row.split()[0], 16) for row in lines.splitlines() if row.endswith(" kernel_base"))
names = bytearray()
entries = bytearray()
for line in lines.splitlines():
    fields = line.split()
    if len(fields) != 4 or fields[2] not in ("t", "T"):
        continue
    address, length = (int(x, 16) for x in fields[:2])
    entries += struct.pack("<III", address - base, length, len(names))
    names += fields[3].encode("ascii") + b"\0"
blob = struct.pack("<I", len(entries) // 12) + entries + names
if not entries or len(blob) > 1048576:
    raise SystemExit("Panic symbols missing or larger than the reserved kernel section")
target.write_bytes(blob.ljust(1048576, b"\0"))
