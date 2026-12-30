"""PyGraphics. Half-open (x,y,width,height) rectangles and packed RGB colors."""

from graphics import atlas


def Color(r, g, b):
    return (r & 255) << 16 | (g & 255) << 8 | (b & 255)


def Point(x, y):
    return x, y


def Size(w, h):
    return w, h


def Rect(x, y, w, h):
    return x, y, w, h


def inside(r, x, y):
    return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]


def clip(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w, h = min(a[0] + a[2], b[0] + b[2]) - x, min(a[1] + a[3], b[1] + b[3]) - y
    if w > 0 and h > 0:
        return x, y, w, h


class Damage:
    def __init__(self, bounds):
        self.bounds = bounds
        self.rects = []

    def add(self, r):
        r = clip(r, self.bounds)
        if not r:
            return
        for i in range(len(self.rects) - 1, -1, -1):
            b = self.rects[i]
            if clip(b, r):
                x, y = min(r[0], b[0]), min(r[1], b[1])
                r = x, y, max(r[0] + r[2], b[0] + b[2]) - x, max(r[1] + r[3], b[1] + b[3]) - y
                self.rects.pop(i)
        self.rects.append(r)
        if len(self.rects) > 24:
            self.rects = [self.bounds]


class Font:
    def __init__(self, atlas, height, spacing=0):
        self.atlas, self.height, self.spacing = atlas, height, spacing

    def glyph(self, c):
        return self.atlas[ord(c) - 32 if " " <= c <= "~" else 31]

    def width(self, s):
        return sum(self.glyph(c)[0] + self.spacing for c in s)


regular = Font(atlas.regular, 19)
bold = Font(atlas.bold, 19)
mono = Font(atlas.mono, 19)
heading = Font(atlas.heading, 28)


class Surface:
    def __init__(self, w, h, storage=None):
        if not (0 < w <= 8192 and 0 < h <= 8192):
            raise ValueError("invalid surface size")
        self.w, self.h = w, h
        self.bounds = self.clip = 0, 0, w, h
        if storage is not None and len(storage)<w*h*4:
            raise ValueError("surface storage too small")
        self.data = bytearray(w * h * 4) if storage is None else storage

    def rect(self, x, y, w, h, c):
        import pyhal

        r = clip(self.clip, (x, y, w, h))
        if r:
            pyhal.pixels(self.data, self.w, r[0], r[1], r[2], r[3], c)

    def fill(self, c):
        self.rect(0, 0, self.w, self.h, c)

    def pixel(self, x, y, c=None):
        if inside(self.clip, x, y):
            if c is None:
                i = (y * self.w + x) * 4
                return self.data[i] | self.data[i + 1] << 8 | self.data[i + 2] << 16
            self.rect(x, y, 1, 1, c)

    def outline(self, x, y, w, h, c):
        self.rect(x, y, w, 1, c)
        self.rect(x, y + h - 1, w, 1, c)
        self.rect(x, y, 1, h, c)
        self.rect(x + w - 1, y, 1, h, c)

    def layer(self, x, y, w, h, source, radius=0, opacity=255, shadow=0, border=None):
        import pyhal

        if w <= 0 or h <= 0:
            return
        bounds = clip(self.clip, (x - shadow, y - shadow, w + 2 * shadow, h + 2 * shadow))
        if bounds:
            a, b, rw, rh = bounds
            pyhal.layer(
                self.data,
                self.w,
                a,
                b,
                rw,
                rh,
                source,
                w,
                h,
                a - x,
                b - y,
                min(radius, w // 2, h // 2),
                opacity,
                shadow,
                border,
            )

    def sprite(self, x, y, size, pixels):
        import pyhal

        r = clip(self.clip, (x, y, size, size))
        if r:
            a, b, w, h = r
            pyhal.sprite(self.data, self.w, a, b, w, h, pixels, size, a - x, b - y)

    def round(self, x, y, w, h, c, r=6):
        self.layer(x, y, w, h, c, r)

    def line(self, x, y, u, v, c):
        if x == u or y == v:
            self.rect(min(x, u), min(y, v), abs(u - x) + 1, abs(v - y) + 1, c)
            return
        dx, dy = abs(u - x), -abs(v - y)
        err = dx + dy
        while True:
            self.pixel(x, y, c)
            if x == u and y == v:
                return
            t = 2 * err
            if t >= dy:
                err += dy
                x += 1 if x < u else -1
            if t <= dx:
                err += dx
                y += 1 if y < v else -1

    def blit(self, src, x, y, area=None):
        import pyhal

        r = clip(self.clip, (x, y, src.w, src.h))
        if r and area:
            r = clip(r, area)
        if r:
            a, b, w, h = r
            pyhal.pixels(self.data, self.w, a, b, w, h, src.data, src.w, a - x, b - y)

    def scroll(self, dy, c):
        self.blit(self, 0, dy)
        self.rect(0, 0 if dy > 0 else self.h + dy, self.w, abs(dy), c)

    def text(self, x, y, s, c, font=regular, align="left", limit=None):
        import pyhal

        for line in s.split("\n"):
            start = x
            if align != "left":
                start -= font.width(line) // (2 if align == "center" else 1)
            for ch in line:
                advance, ox, oy, w, h, bitmap = font.glyph(ch)
                if limit is not None and start + advance > x + limit:
                    break
                if start >= self.w:
                    break
                if w and h:
                    r = clip(self.clip, (start + ox, y + oy, w, h))
                    if r:
                        a, b, rw, rh = r
                        pyhal.mask(
                            self.data, self.w, a, b, rw, rh, bitmap, w, a - start - ox, b - y - oy, c
                        )
                start += advance + font.spacing
            y += font.height
