# Graphics architecture

The display path runs inside the guest. After the [UEFI handoff](boot-process.md)
the native kernel establishes mappings, IRQs and the runtime. PyKernel and PyInit
bring up the console, RAM filesystem, scheduler and commands. `desktop.install`
registers commands, then starts a session if the boot flags and framebuffer allow it.

| Layer | Responsibility |
|---|---|
| [PyInput](input-subsystem.md) | Consume tagged bytes, decode modifiers and mouse packets, timestamp events |
| [PyDesktop](window-manager.md) | Own the session, routes, geometry, focus, application registry integration and menus |
| [PyGUI](pygui-api.md) | Paint clipped controls into each application surface and dispatch callbacks |
| PyGraphics | Choose colors, compute geometry, measure text and clip drawing operations |
| [PyCompositor](compositor.md) | Redraw damaged regions of the backbuffer, then present |
| [PyHAL](framebuffer.md) | Validate spans, accelerate bulk operations and access GOP memory |

PyGraphics stores points and sizes as pairs and rectangles as `(x, y, width, height)`.
The right and bottom edges are exclusive. `clip(a,b)` returns an intersection or
`None`. `Surface.clip` constrains writes. Save and restore it when manually
drawing a child. `blit(source,x,y,area)` interprets area in destination coordinates.

```python
from graphics import Color, Surface, bold

card = Surface(320, 120)
card.fill(Color(24, 40, 62))
card.round(12, 12, 296, 96, 0x245570)
card.text(160, 48, "Hello from PyOS", 0xffffff, bold, "center")
# Inside a window's paint method, call surface.blit(card, 20, 50).
```

Read a pixel with `pixel(x,y)` or set one with a third color argument.
`line` handles horizontal, vertical and general segments. `rect` fills a region,
`outline` draws edges and `scroll(dy,color)` moves the contents vertically
and fills exposed rows. Surface-to-surface copies also draw opaque bitmaps.

Each font supplies advances, spacing, line height, offsets, masks and `width(text)`
for one line. `text` supports multiple lines, alignment and a width limit.
Regular, bold, mono and heading masks cover printable ASCII with a question-mark
fallback. The console has its own public-domain 8×8 font stretched to 8×16.
`tools/font-atlas.py` optionally regenerates the desktop atlas from Debian
DejaVu 2.37-8 using Pillow. See [notices](../THIRD_PARTY_NOTICES.md).
Wallpaper, icons, pointers and themes are frozen Python resources. Normal builds
stage them with the other modules. No guest font engine or external files are needed.

## Composited drawing

`Surface.layer` accepts a solid RGB value or a tightly packed XRGB surface buffer.
It clips the destination including shadow margins. The native implementation in
`runtime/ports/pyos/composite.h` uses coverage at rounded corners, an optional
one-pixel stroke, constant opacity and a soft shadow. It copies opaque interior
spans directly. `Surface.sprite` blends square premultiplied ARGB32 icons over
the destination. The wallpaper generator evaluates fixed-point cubic curves
in Python and passes a column of gradient stops to `pyhal.ramp`.

The original icon drawings live in `tools/desktop-icons.py`. To regenerate
`graphics/icons.py` run `python3 tools/desktop-icons.py` from the root on Linux
with Cairo and librsvg installed. Ordinary builds consume the checked-in data.
Neither library runs in the guest. The renderer uses the CPU and GOP framebuffer.
