# PyCompositor

`desktop/compositor.py` holds a full-size cached wallpaper and backbuffer, a
52-pixel panel, an optional menu and one surface per window. Icons and labels
are drawn when rebuilding the wallpaper. Menus and taskbar entries reflect the
live registry and session. A minimized window retains its surface for restoration.

1. Clip damage to the screen. Merge intersecting rectangles by bounding box.
   More than 24 pending regions triggers one full repaint.
2. Render dirty visible windows into their own surfaces. Movement reuses pixels.
   Moving, hiding and destroying windows damage their old extent including
   the four-pixel horizontal and five-pixel vertical shadow offset.
3. For each changed region, copy the wallpaper, then composite opaque shadows
   and windows from back to front. Add the panel, popup, error message and
   pointer in that order. Only glyph edges use coverage blending.
4. Present each composed rectangle through `pyhal.present`. Movement damages
   both the old and new cursor regions. This restores underlying content
   without relying on a separate saved cursor background.

No work is presented without damage or a panel update. A 30 ms minimum interval
paces presentation. With uptime enabled the idle panel refreshes once per second.
`desktop-info` reports frames, presents, summed render and copy time, maximum
frame time, number of regions and bytes written. Its graphics value sums live
surface payloads, including minimized windows. It excludes allocator overhead,
font data, cursor tuples and stale objects awaiting collection. See
[measurements](graphics-performance.md) for the timer resolution and workload.
