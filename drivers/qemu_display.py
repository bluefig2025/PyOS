"""Mode setting for the QEMU Standard VGA linear framebuffer after ExitBootServices."""

import pyhal

MODES = (
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1280, 800),
    (1360, 768),
    (1440, 900),
    (1600, 900),
    (1920, 1080),
)
INDEX, DATA = 0x1CE, 0x1CF


def reg(index, *value):
    pyhal.port(INDEX, 2, index)
    return pyhal.port(DATA, 2, *value)


def supported(context):
    w, h, stride, fmt = pyhal.framebuffer()
    addr = pyhal.platform()[3]
    if (w, h) not in MODES or stride != w or fmt != 1 or not addr or addr + (8 << 20) > 1 << 32:
        return False
    if not any(
        (d.vendor, d.product, d.bars.get(0)) == (0x1234, 0x1111, ("mmio", addr))
        for d in context.hw.pci
    ):
        return False
    # Verify the adapter, live scanout and aperture before allowing any writes.
    return (
        reg(0) == 0xB0C5
        and reg(10) >= 128
        and reg(4) & 0x41 == 0x41
        and (reg(1), reg(2), reg(3), reg(6), reg(8), reg(9)) == (w, h, 32, w, 0, 0)
    )


def program(width, height):
    reg(4, 0)
    reg(1, width)
    reg(2, height)
    reg(3, 32)
    reg(4, 0x41)
    reg(6, width)
    reg(8, 0)
    reg(9, 0)
    if (reg(1), reg(2), reg(3), reg(6)) != (width, height, 32, width) or reg(4) & 0x41 != 0x41:
        raise OSError("Display rejected the requested mode")
    pyhal.scanout(width, height)


def switch(context, target):
    if target not in MODES or not supported(context):
        raise ValueError("Unsupported display mode")
    previous = pyhal.framebuffer()[:2]
    if previous == target:
        return
    try:
        program(*target)
    except Exception:
        program(*previous)
        raise
    context.stdout.framebuffer.resize()
    context.log.log("INFO", "Standard VGA %dx%d" % target)
