"""Original vector-like pixel artwork. All coordinates scale with the GOP mode."""

from graphics import Surface, Color, bold, regular

NIGHT = 0x111627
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
    from graphics.icons import apps

    if i == 9:
        from graphics.browser_icon import pixels
        s.sprite(x - 8, y - 5, 64, pixels)
    elif i == 8:
        s.round(x, y, 48, 48, 0x70E3C6, 12)
        s.text(x + 24, y + 15, "Qt", 0x101727, bold, "center")
    else:
        s.sprite(x, y, 48, apps[8 if i == -1 else i])


def spline(points, t):
    # Catmull-Rom with fixed-point samples and repeated end knots.
    i, k = divmod(t * (len(points) - 1), 16384)
    a, b, c, d = (points[min(len(points) - 1, max(0, i + j))] for j in (-1, 0, 1, 2))
    p = (2 * a - 5 * b + 4 * c - d) * 16384 + k * (3 * (b - c) + d - a)
    p = (c - a) * 16384 + k * p // 16384
    return 2 * b * 16384 + k * p // 16384


def flow(s):
    import pyhal

    # Each edge has an independent curvature and a horizontal color gradient.
    curves = [
        (0, 0, 0, 0, 0, 0, 0, 0),
        (13, 19, 25, 26, 19, 10, 7, 9),
        (36, 43, 49, 42, 25, 14, 13, 19),
        (50, 56, 53, 43, 27, 20, 21, 33),
        (71, 64, 55, 45, 35, 34, 46, 55),
        (76, 70, 59, 51, 50, 61, 69, 66),
        (79, 81, 84, 82, 77, 73, 70, 67),
        (95, 96, 97, 93, 84, 79, 74, 69),
        (100, 100, 100, 100, 100, 100, 100, 100),
    ]
    palettes = [
        (0x101435, 0x182160, 0x081232),
        (0x24336F, 0x255BE0, 0x103E9D),
        (0x795FF7, 0x50CAFF, 0x3365F7),
        (0xE3ADFF, 0x90FAFF, 0x808AFF),
        (0xFF8FBA, 0x524DEC, 0x5238B5),
        (0x9342CD, 0x232492, 0x170F51),
        (0x312083, 0x101E62, 0x111342),
        (0x4C6DFF, 0x1B2E89, 0x161841),
        (0x111E57, 0x0C1646, 0x090E29),
    ]
    edges = [
        (0x979BFF, 0x38BBFF, 0x344FED),
        (0xFBD0FF, 0x2427A6, 0x13134A),
        (0x42259A, 0x1A174B, 0x200D49),
        (0x784CFF, 0x5080FF, 0x3738B5),
    ]
    stops = [0] * 26
    for x in range(s.w):
        t = x * 16384 // s.w
        part = t // 8192
        phase = t % 8192
        colors = [mix(row[part], row[part + 1], phase, 8192) for row in palettes + edges]
        prev = idx = 0
        for i, row in enumerate(curves):
            pos = max(prev, spline(row, t) * s.h // 12800)
            stops[idx] = pos
            stops[idx + 1] = colors[i]
            idx += 2
            if i in (2, 3, 4, 6):
                pos += 384
                stops[idx] = pos
                stops[idx + 1] = colors[9 + (2, 3, 4, 6).index(i)]
                idx += 2
            prev = pos
        pyhal.ramp(s.data, s.w, x, s.h, stops)
    return s


def landscape(w, h, style, tint, storage=None):
    s = Surface(w, h, storage)
    if style == 3:
        return flow(s)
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
        s.rect(
            0, y, w, 1, mix(0x747CB3 if not style else 0x478A99, 0x0E1937, y - horizon, h - horizon)
        )
    for j in range(260):
        seed = seed * 16807 % 2147483647
        y = seed % (h - horizon)
        width = 3 + seed % 41
        dx = (seed // 53) % (60 + y) - 30 - y // 2
        if j % 2:
            s.rect(
                sun + dx - width // 2,
                horizon + y,
                width,
                1,
                mix(0xFFCEA3, 0x344070, y, h - horizon),
            )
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
