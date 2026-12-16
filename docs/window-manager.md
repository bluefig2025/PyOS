# Window and application lifecycle

`desktop/session.py` combines the compositor with focus, window placement and
event routing. `windows` is bottom-to-top stacking order. `tabs` preserves
launch order for task switching. Each window belongs to one of four
workspaces. Local switching includes minimized windows on the active workspace.
Moving a window to another workspace updates its membership and stacking order.
Tiling saves a floating rectangle independently of maximization. The top panel
and dock reserve space even when a window fills the work area. The last visible window owns keyboard focus.
Raising moves a window to the end, unhides it and invalidates its surface.
Minimization sets WAITING, exposes the underlying area and selects the next
visible window. Maximization saves the old rectangle and fills the work area.
Resizing clamps dimensions to app minima and the work area, allocates before
replacing the old surface and clamps placement. Title bars stay accessible.

A registry factory constructs a CREATED window. Launch sizes it, optionally opens
a path and registers it as RUNNING. The cooperative loop steps the scheduler,
drains bounded input, polls serial, calls visible window updates, presents and
halts until an interrupt. An app must return promptly from each callback.

Normal close can request confirmation. Removal clears capture, hover references
and tab membership, destroys descendants and drops the surface during
CLOSING → CLOSED. GC reclaims unreferenced objects. Expected file or value
errors during commands show a message. Unexpected guarded callback failures
mark FAILED, remove the window and report an error with a serial traceback.
Session-level exceptions trigger console recovery. Each registered client has
its own ring 3 interpreter. A worker exit also removes its window and releases
retained file references, including when the window is on another workspace.
Application callbacks return serialized draw commands through the
[window server](../desktop/client.py).

Logout checks for modified editors before ending the session. The finalizer
drops the session reference, restores console drawing and requests collection.
PyInit's service and RAM VFS outlive the session. See [controls](desktop-guide.md).
