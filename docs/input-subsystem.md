# PyInput

IRQ1 and IRQ12 share a 1,024-slot ring with one slot reserved to distinguish
full from empty. The status register supplies the auxiliary bit. The handler
stores the data byte and tag, then acknowledges the active interrupt controller. Text mode skips tagged
mouse bytes. Each desktop pass snapshots the queue and takes up to 96 bytes,
leaving room for the scheduler, application updates, serial input and rendering.
Overflow drops new bytes and increments a cumulative counter. On a change the
consumer resets the keyboard, pending mouse packet, stored buttons and capture.

The supervisor sends batches of up to 24 bytes to the protected `drv-input`
process. It returns value copies of decoded events. The desktop retains
capture, click timing and window routing. Text mode also uses the worker
for keyboard decoding after hardware initialization.

`pyinput.Input` uses translated Set 1 scancodes and the [mouse decoder](mouse-driver.md).
Events carry the PIT time at decoding, kind, key code, text, modifiers, coordinates,
deltas, button mask and target as applicable. Printable keys produce a KEY_DOWN
and TEXT_INPUT pair. KEY_UP updates modifier state. Global shortcuts run before
the active window. Pointer events hit the highest visible window, then convert
to window-local coordinates for controls. FOCUS_LOST and FOCUS_GAINED invalidate
decorations and notify the old and new owners.

The left button captures a title, grip or client until release. Captured motion
updates geometry or sends DRAG even outside the window. A release over the same
client within five pixels of Manhattan displacement generates CLICK. Two clicks
on the same target within 420 ms and six pixels set the double flag. A right
press on empty desktop opens shortcuts. `desktop-info` exposes depth, sampled
peak, dropped bytes, decoded event count and packet errors. These counters cannot
detect keystrokes lost before reaching the controller.
