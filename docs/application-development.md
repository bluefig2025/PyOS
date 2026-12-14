# Developing a graphical application

PyDesktop supplies the event loop. Subclass `gui.window.Window` and let the
desktop own creation, focus, rendering and teardown. The eight bundled apps
are working examples. For a small local experiment, add `applications/hello.py`.

```python
from gui import Button, Label, Layout
from gui.window import Window


class Hello(Window):
    def __init__(self, desktop, spec):
        super().__init__(desktop, spec)
        self.label = self.add(Label("Welcome to PyDesktop"))
        self.button_widget = self.add(Button("Click me", self.clicked))
        self.layout = Layout(vertical=True, padding=20, margin=10)

    def clicked(self):
        self.label.set_text("The button works!")

    def paint(self, surface, theme):
        self.layout.apply(
            (1, 39, self.w - 2, self.h - 40),
            [(self.label, 0), (self.button_widget, 38)],
        )
```

To try it without adding another icon, import `Hello` into
`applications/registry.py` and temporarily replace the Calculator entry with
`("hello", "Hello", "Try a button", "Accessories", COLORS[5], (440, 280), Hello)`.
Rebuild with `make run-desktop`. Launch Hello and click the button, then resize.
Restore the original entry before running the release tests. A permanent new
entry also needs a corresponding color and indexed drawing in `desktop/art.py`
and space in the launcher at the smallest supported resolution.

The registry fields are command, label, description, category, icon color,
initial size and factory. The entry order determines the icon artwork.
When opening files from another window, call `self.desktop.launch("pyedit", path)`.
Use `self.fs` for RAM and mounted storage and `self.context.scheduler` for cooperative work.
Keep `update(now)` short, invalidate only after changes and never wait inside a
button handler for more input. Use `ask` for confirmations. Override `close` to
protect unsaved edits and call `self.desktop.remove(self)` after approval.

This is an internal, privileged API. There is no package loader, process sandbox
or compatibility layer for external desktop applications.
