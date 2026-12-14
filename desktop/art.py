"""Original vector-like pixel artwork. All coordinates scale with the GOP mode."""

from graphics import Surface, Color, bold, regular

NIGHT = 0x101B30
WHITE = 0xF4F8FF
MINT = 0x69EFCB
COLORS = (0x32445F, 0xFFBD64, 0x58BBFF, 0x42DEB2, 0xB49AFE, 0xFF927C, 0x62DCF4, 0xFFC897)


def mix(a, b, n, d):
    return sum(((((a >> i) & 255) * (d - n) + ((b >> i) & 255) * n) // d) << i for i in (0, 8, 16))


def disc(s, x, y, r, c):
    k = r
    for j in range(r + 1):
        while k * k + j * j > r * r:
            k -= 1
        s.rect(x - k, y - j, 2 * k + 1, 1, c)
        if j:
            s.rect(x - k, y + j, 2 * k + 1, 1, c)


def icon(s, i, x, y):
    c = COLORS[i]
    s.round(x, y, 40, 40, c, 10)
    ink = WHITE if i == 0 else NIGHT
    if i == 0:
        for j in (0, 1, 2):
            s.line(x + 9, y + 12 + j, x + 16, y + 19 + j, MINT)
            s.line(x + 16, y + 19 + j, x + 9, y + 26 + j, MINT)
        s.rect(x + 20, y + 26, 11, 3, WHITE)
    if i == 1:
        s.round(x + 6, y + 10, 13, 9, 0xB46928, 3)
        s.round(x + 6, y + 14, 28, 17, 0xAB6225, 3)
        s.round(x + 7, y + 17, 26, 14, 0xFFF1CD, 3)
    if i == 2:
        s.round(x + 10, y + 7, 20, 26, WHITE, 3)
        for j in (13, 18, 23, 28):
            s.rect(x + 14, y + j, 9 if j == 28 else 12, 2, 0x3775AA)
    if i == 3:
        for j, h in enumerate((11, 21, 16, 24)):
            s.round(x + 9 + j * 6, y + 31 - h, 4, h, ink, 1)
    if i == 4:
        for j, v in enumerate((15, 26, 18)):
            yy = y + 11 + j * 9
            s.rect(x + 8, yy, 24, 2, ink)
            disc(s, x + v, yy, 4, ink)
            disc(s, x + v, yy, 2, WHITE)
    if i == 5:
        s.round(x + 9, y + 7, 22, 7, ink, 2)
        for a in range(3):
            for b in range(2):
                s.round(x + 9 + a * 8, y + 18 + b * 8, 6, 6, ink, 2)
    if i == 7:
        s.round(x + 7, y + 8, 26, 24, ink, 4)
        s.rect(x + 10, y + 11, 20, 11, 0x7086A0)
        s.rect(x + 11, y + 26, 9, 2, WHITE)
        disc(s, x + 27, y + 27, 2, MINT)
    if i == 6:
        disc(s, x + 20, y + 12, 2, ink)
        s.rect(x + 18, y + 18, 4, 12, ink)


def landscape(w, h, style, tint):
    s = Surface(w, h)
    if style == 2:
        s.fill(tint)
        return s
    colors = (
        (0x0C163C, 0x334983, 0xA68ACC, 0xFFB796, 0xFDA4A4)
        if not style
        else (0x08182C, 0x125573, 0x41A4AA, 0xB4EDD0, 0x87D4D6)
    )
    horizon = h * 63 // 100
    sun = w * 68 // 100
    for y in range(horizon):
        n = y * 4
        j = n // horizon
        s.rect(0, y, w, 1, mix(colors[j], colors[j + 1], n % horizon, horizon))
    seed = 71
    for j in range(144):
        seed = seed * 16807 % 2147483647
        x = seed % w
        y = (seed // w) % (h * 38 // 100)
        s.rect(x, y, 1 + j % 2, 1 + j % 2, 0xC9D5FA if j % 3 else 0x8586BD)
        if j % 23 == 0:
            s.rect(x - 2, y, 5, 1, WHITE)
            s.rect(x, y - 2, 1, 5, WHITE)
    disc(s, sun, h * 45 // 100, h // 12, 0xFFEDC7)
    for j in range(8):
        y = h * 46 // 100 + j * h // 110
        dy = y - h * 45 // 100
        radius = h // 12
        while radius and radius**2 + dy**2 > (h // 12) ** 2:
            radius -= 1
        s.rect(sun - radius, y, 2 * radius, 1 + j // 3, colors[3])
    for y in range(horizon, h):
        s.rect(0, y, w, 1, mix(0x747CB3 if not style else 0x478A99, 0x0E1937, y - horizon, h - horizon))
    for j in range(260):
        seed = seed * 16807 % 2147483647
        y = seed % (h - horizon)
        width = 3 + seed % 41
        dx = (seed // 53) % (60 + y) - 30 - y // 2
        if j % 2:
            s.rect(sun + dx - width // 2, horizon + y, width, 1, mix(0xFFCEA3, 0x344070, y, h - horizon))
        else:
            s.rect(seed % w, horizon + y, width, 1, 0x6474A4)
    # Piecewise ridgelines at different depths across a reflected lake.
    for layer, points in enumerate(
        (
            [38, 44, 41, 53, 45, 49, 55, 47, 56, 53, 59, 51, 55, 43, 48, 40, 44],
            [47, 49, 55, 52, 57, 60, 56, 60, 62, 59, 63, 66, 61, 57, 60, 50, 46],
            [54, 58, 62, 61, 67, 70, 74, 76, 84, 89, 105, 91, 80, 73, 69, 64, 59],
            [60, 67, 70, 72, 80, 83, 90, 98, 104, 110, 110, 105, 94, 87, 80, 77, 74],
        )
    ):
        color = (
            (0x605687, 0x393F72, 0x202C55, 0x111D39)[layer]
            if not style
            else (0x356B83, 0x245268, 0x12374E, 0x0C2438)[layer]
        )
        for x in range(w):
            a = x * 16 // w
            n = x * 16 % w
            y = (points[a] * (w - n) + points[a + 1] * n) * h // (100 * w)
            seed = seed * 16807 % 2147483647
            y += seed % 4
            bottom = horizon + layer * 3 if layer < 2 else h
            if bottom > y:
                s.rect(x, y, 1, bottom - y, color)
                if layer >= 2 and seed % 10 == 0:
                    height = 6 + seed % (7 + layer * 4)
                    for t in range(0, height, 3):
                        s.rect(x - t // 5, y - height + t, 1 + t * 2 // 5, 4, color)
    return s


def cursor(shape, accent):
    s = Surface(22, 24)
    s.fill(0)
    if shape == "arrow":
        for y in range(19):
            s.rect(1, y + 1, min(15, y + 1), 1, 0x010914)
        for y in range(15):
            s.rect(3, y + 4, min(11, y + 1), 1, accent)
        for j in range(8):
            s.rect(7 + j // 2, 14 + j, 6, 1, 0x010914)
            s.rect(8 + j // 2, 14 + j, 3, 1, accent)
        s.line(1, 20, 8, 14, 0x010914)
    elif shape == "text":
        for d, c in ((1, 0x010914), (0, accent)):
            s.rect(10 - d, 2 - d, 2 + d * 2, 20 + d * 2, c)
            for y in (2, 20):
                s.rect(6 - d, y - d, 10 + 2 * d, 2 + 2 * d, c)
    else:
        for j in range(15):
            s.rect(2 + j, 3 + j, 5, 5, 0x010914)
            s.rect(3 + j, 4 + j, 2, 2, accent)
        for j in (2, 13):
            s.rect(j, j + 1, 7, 2, accent)
            s.rect(j, j + 1, 2, 7, accent)
    return [(x, y, s.pixel(x, y)) for y in range(24) for x in range(22) if s.pixel(x, y)]
