"""Window-local drawing commands. Pixels and the screen stay in the compositor."""

regular, bold, mono, heading = range(4)


class Icons:
    small = tuple(range(8))
    symbols = {"folder": 8, "file": 9}


icons = Icons()


def inside(r, x, y):
    return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]


def clip(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w, h = min(a[0] + a[2], b[0] + b[2]) - x, min(a[1] + a[3], b[1] + b[3]) - y
    if w > 0 and h > 0:
        return x, y, w, h


class Surface:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.bounds = self.clip = (0, 38, w, h - 38)
        self.ops = []

    def rect(self, x, y, w, h, c):
        self.ops.append((0, x, y, w, h, c))

    def fill(self, c):
        self.rect(0, 0, self.w, self.h, c)

    def text(self, x, y, text, c, font=regular, align="left", limit=None):
        self.ops.append((1, x, y, text[:512], c, font, align, limit))

    def layer(self, x, y, w, h, c, r=0, alpha=255, shadow=0, border=None):
        self.ops.append((2, x, y, w, h, c, r, alpha, shadow, border))

    def round(self, x, y, w, h, c, r=6):
        self.layer(x, y, w, h, c, r)

    def sprite(self, x, y, size, index):
        self.ops.append((3, x, y, size, index))

    def outline(self, x, y, w, h, c):
        self.ops.append((4, x, y, w, h, c))
