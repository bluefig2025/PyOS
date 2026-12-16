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

To test this example with the Calculator icon, import `Hello` in
`libraries/user/window_server.py` inside `main`. Point the `pycalculator`
constructor there to `Hello` and rebuild with `make run-desktop`. Restore
the Calculator constructor before running the application tests.

The registry in `applications/registry.py` describes the launcher entry,
color, size and supervisor-side `Client`. The actual widget and callback code
is frozen into the ring 3 image. Each window receives input events and
returns a list of content drawing commands. The server owns the framebuffer,
placement, clipping, title bar, focus and lifetime. New application services
require a specific operation in `desktop/client.py`. Keep the operation
restricted to the appropriate application ID. User programs cannot claim
a window's service channel by choosing the same filename.

Use `ask` for confirmations and `self.desktop.remove(self)` to close.
Callbacks have a bounded number of turns. Avoid blocking inside a callback.
There is no external package loader or dynamic registration API.
