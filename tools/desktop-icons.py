"""Compile original vector icons for PyDesktop. Optional host dependencies: librsvg and Cairo."""

import ctypes as ct
from pathlib import Path

ptr, num = ct.c_void_p, ct.c_int


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn


r = ct.CDLL("librsvg-2.so.2")
c = ct.CDLL("libcairo.so.2")
load = bind(r, "rsvg_handle_new_from_data", ptr, ct.c_char_p, ct.c_size_t, ptr)
draw = bind(r, "rsvg_handle_render_cairo", num, ptr, ptr)
unref = bind(r, "g_object_unref", None, ptr)
surface = bind(c, "cairo_image_surface_create", ptr, num, num, num)
context = bind(c, "cairo_create", ptr, ptr)
scale = bind(c, "cairo_scale", None, ptr, ct.c_double, ct.c_double)
data = bind(c, "cairo_image_surface_get_data", ptr, ptr)
free = bind(c, "cairo_surface_destroy", None, ptr)
close = bind(c, "cairo_destroy", None, ptr)
flush = bind(c, "cairo_surface_flush", None, ptr)


def raster(svg, size):
    raw = ('<svg width="48" height="48" xmlns="http://www.w3.org/2000/svg">' + svg + "</svg>").encode()
    icon = load(raw, len(raw), None)
    if not icon:
        raise ValueError(raw)
    canvas = surface(0, size, size)
    cr = context(canvas)
    scale(cr, size / 48, size / 48)
    if not draw(icon, cr):
        raise ValueError(raw)
    flush(canvas)
    result = ct.string_at(data(canvas), 4 * size * size)
    unref(icon)
    close(cr)
    free(canvas)
    return result


def tile(a, b, glyph):
    return f"""<defs><linearGradient id="g" x2=".28" y2="1">
    <stop stop-color="#{a}"/><stop offset="1" stop-color="#{b}"/></linearGradient></defs>
    <rect x="1" y="1" width="46" height="46" rx="12" fill="url(#g)" stroke="white" stroke-opacity=".23"/>
    {glyph}"""


def path(d, color="fff", width=3):
    return f'<path d="{d}" stroke="#{color}" fill="none" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'


def circle(x, y, r, c="fff"):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="#{c}"/>'


def box(x, y, w, h, r, c):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="#{c}"/>'


gear = (
    "".join(
        f'<rect x="20" y="3" width="8" height="12" rx="2" fill="#fff" transform="rotate({45*i} 24 24)"/>'
        for i in range(8)
    )
    + '<circle cx="24" cy="24" r="11" fill="none" stroke="white" stroke-width="9"/>'
)
logo = """<path fill="#87edff" d="M2 17Q0 15 3 13L22 3Q24 2 26 3L45 13Q48 15 45 17L26 27Q24 28 22 27Z"/>
<path fill="#8c9dff" d="M2 25L8 22L24 30L40 22L46 25Q47 26 45 27L25 37H23L3 27Q1 26 2 25Z"/>
<path fill="#b597ff" d="M2 34L8 31L24 39L40 31L46 34Q47 35 45 36L25 46H23L3 36Q1 35 2 34Z"/>"""
folder = """<defs><linearGradient id="f" x2="0" y2="1"><stop stop-color="#ffe092"/><stop offset="1" stop-color="#ff9c36"/></linearGradient></defs>
<path fill="#f58b26" d="M2 12Q2 7 7 7H17Q19 7 21 10L23 12H41Q46 12 46 17V36Q46 41 41 41H7Q2 41 2 36Z"/>
<rect x="5" y="15" width="38" height="17" rx="3" fill="#fff8e8"/>
<path fill="url(#f)" stroke="#ffdf9d" stroke-width=".8" d="M1 23Q1 18 6 18H42Q47 18 47 23L45 37Q45 42 40 42H8Q3 42 3 37Z"/>"""
icons = [
    tile("425274", "161d36", path("M11 14L21 24L11 34", "8df6ec", 3.6) + path("M24 34H36")),
    folder,
    tile(
        "67dbff",
        "3674ed",
        box(11, 7, 26, 34, 4, "ffffff")
        + path("M16 15H31M16 21H30M16 27H24", "599cff", 2.4)
        + """<path d="M20 37L22 31L36 17L41 22L27 36Z" fill="#304caa"/><path d="M23 31L34 20L38 24L27 35L21 37Z" fill="#ffc450"/>""",
    ),
    tile(
        "56e7bb",
        "009e9e",
        box(7, 10, 34, 28, 5, "12394b") + path("M10 25H16L20 17L25 32L29 21L32 25H38", "6fffe1", 2.7),
    ),
    tile("a8b4d3", "525e81", '<g transform="translate(4 4) scale(.833)">' + gear + "</g>"),
    tile(
        "ff967d",
        "ea476a",
        box(10, 8, 28, 10, 3, "fff7f5")
        + "".join(
            box(10 + 10 * i, 22 + 10 * j, 8, 7, 2, "7d2144" if i < 2 else "fff7f5")
            for i in range(3)
            for j in range(2)
        ),
    ),
    tile("9c95ff", "6250dc", logo),
    tile(
        "d0e1fc",
        "7286b5",
        box(6, 9, 36, 30, 6, "263960")
        + box(9, 12, 30, 17, 3, "6279a5")
        + path("M13 34H23", "c7dcff", 2)
        + circle(34, 34, 2, "6affcf")
        + circle(24, 20, 6, "d5e1fb")
        + circle(24, 20, 2, "3c5479"),
    ),
    tile(
        "917fff",
        "554de2",
        "".join(circle(13 + 11 * i, 13 + 11 * j, 3.15) for i in range(3) for j in range(3)),
    ),
]
symbols = {
    "logo": logo,
    "power": path("M24 5V23M14 11A17 17 0 1 0 34 11", "fff", 4.4),
    "memory": path("M4 26H12L19 9L28 39L34 21L38 26H44", "9fe6ff", 4.5),
    "search": '<circle cx="20" cy="20" r="13" fill="none" stroke="#b7c7ed" stroke-width="4"/>'
    + path("M30 30L42 42", "b7c7ed", 4),
    "gear": gear,
    "down": path("M9 17L24 32L39 17", "c9d5f7", 5),
    "close": path("M11 11L37 37M37 11L11 37", "fff", 4),
    "max": path("M10 10H38V38H10Z", "fff", 3.6),
    "restore": path("M10 17H31V38H10ZM17 12V9H39V31H36", "fff", 3.6),
    "min": path("M10 29H38", "fff", 4),
    "folder": folder,
    "file": '<path d="M9 3H29L39 13V44H9Z" fill="#7c9ce9"/><path d="M29 3L39 13H29Z" fill="#dbeaff"/>'
    + path("M15 23H32M15 30H27"),
}
with Path("graphics/icons.py").open("w") as out:
    print("# Generated by tools/desktop-icons.py. Premultiplied BGRA.", file=out)
    for key, size in [("apps", 48), ("small", 20)]:
        print(key + " = (", file=out)
        for svg in icons:
            print(repr(raster(svg, size)) + ",", file=out)
        print(")", file=out)
    print("symbols = {", file=out)
    for key, svg in symbols.items():
        print(repr(key) + ": " + repr(raster(svg, 24 if key == "logo" else 18)) + ",", file=out)
    print("}", file=out)
