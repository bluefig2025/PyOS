"""Present the X server's pointer without baking it into the cached root."""

import struct
import pyhal
from graphics import clip


class XPointer:
    def __init__(self):
        self.packet = b""
        self.rect = None
        self.saved = bytearray()
        self.flags = bytearray()
        self.x = self.y = self.serial = 0
        self.w = self.h = self.xhot = self.yhot = 0

    def update(self, proc, addr, size, bounds):
        # The display bridge sends packed, premultiplied ARGB, not Xlib's
        # machine-sized longs. Limit allocations even for a huge client pixmap.
        if not 16 <= size <= 16 + 512 * 512 * 4:
            raise ValueError("cursor size")
        data = proc.get(addr, size)
        if data == self.packet:
            return False
        x, y, w, h, hx, hy, serial = struct.unpack_from("<hhHHHHI", data)
        if w > 512 or h > 512 or len(data) != 16 + w * h * 4:
            raise ValueError("cursor geometry")
        self.x, self.y, self.w, self.h, self.xhot, self.yhot, self.serial = (
            x,
            y,
            w,
            h,
            hx,
            hy,
            serial,
        )
        self.packet = data
        self.pixels = data[16:]
        self.rect = clip(bounds, (x - hx, y - hy, w, h))
        if len(self.saved) < w * h * 4:
            self.saved = bytearray(w * h * 4)
        return True

    def capture(self, pid, addr, root, damage, first):
        _, _, w, h = damage
        if first or damage == root.bounds or w * h < 1024:
            pyhal.app(9, pid, addr, root.data, damage)
            return None
        size = ((w + 31) // 32) * h
        if len(self.flags) < size:
            self.flags = bytearray(size)
        pyhal.app(9, pid, addr, root.data, damage, self.flags)
        return self.flags

    def present(self, root, damage, previous, changed, flags=None):
        # Temporarily composite into the clean root. Both rectangles can
        # overlap, so draw the new sprite before presenting either one.
        if self.rect:
            x, y, w, h = self.rect
            pyhal.pixels(self.saved, w, 0, 0, w, h, root.data, root.w, x, y)
            pyhal.sprite(
                root.data,
                root.w,
                x,
                y,
                w,
                h,
                self.pixels,
                self.w,
                x - self.x + self.xhot,
                y - self.y + self.yhot,
            )
        try:
            count = copied = 0
            regions = []
            if flags is not None:
                copied = pyhal.present(root.data, *damage, flags)
                count = int(copied > 0)
            else:
                regions.append(damage)
            if changed and damage != root.bounds:
                if previous != self.rect:
                    regions.append(previous)
                regions.append(self.rect)
            for r in regions:
                if r:
                    pyhal.present(root.data, *r)
                    count += 1
                    copied += r[2] * r[3] * 4
            return count, copied
        finally:
            if self.rect:
                pyhal.pixels(root.data, root.w, x, y, w, h, self.saved, w, 0, 0)
