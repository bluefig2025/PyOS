# PyCompositor

`desktop/compositor.py` manages the cached wallpaper, screen backbuffer,
38-pixel top panel, dock, optional popup and one surface per window.
`desktop/shell.py` handles the panel, workspaces, app search, calendar and dock.
Each application uses a private user-mode PyGUI instance. The compositor
clips its drawing list to its own content area and paints the title bar last. PyOS has no
X server, X11 client protocol or host window dependency inside the guest.

1. Clip damage to the screen and merge intersecting rectangles. More than
   24 pending regions trigger a full repaint. Moving a window invalidates
   both extents including a 16-pixel margin for its shadow.
2. Repaint dirty windows that are visible on the current workspace. Movement
   reuses cached window pixels. Other workspaces and minimized windows retain
   their surfaces. Switching workspaces damages the full display.
3. For each region, scan from front to back for an opaque window interior
   that covers the entire region. Begin with that surface when possible.
   Otherwise begin with the cached wallpaper. Draw remaining layers in stacking
   order. The opaque interior fast path excludes rounded corners and borders.
4. Add panel, dock, hover label, popup, error and cursor in order. Invalidate
   both cursor positions on motion so the new frame restores exposed pixels.
5. Send each changed rectangle to `pyhal.present`. A minimum interval of 16 ms
   spaces updates. With a 10 ms timer tick the effective minimum is 20 ms.
   A quiet desktop with a valid clock updates the panel each minute.

`desktop-info` reports the active workspace, frames, presents, accumulated render
and copy time, maximum frame time, region count and bytes written. Graphics
memory sums live surface payloads, including those on hidden workspaces.
It excludes allocator overhead, frozen artwork, fonts, cursor tuples and
unreferenced objects awaiting collection. See [measurements](graphics-performance.md).
