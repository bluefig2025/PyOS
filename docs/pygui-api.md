# PyGUI API

Import `Window` from `gui.window` and controls from `gui`. A window owns a
surface and its widgets. All widget rectangles are in window-local pixels,
including nested panels. Reserve the top 39 pixels and border for decoration.
The rendering path intersects each widget with the current clip before drawing
children. The window supplies the active light or dark `Theme` to `paint(s,t)`.

| API | Contract |
|---|---|
| `Widget(rect)`, `Panel(rect)` | `add(child)` sets parent and returns the child. `invalidate()` propagates to the window. `destroy()` recursively detaches children. |
| `Label(text)`, `Button(text, action)` | `set_text` invalidates. Buttons run a zero-argument callback on click or focused Enter. |
| `Checkbox(text, value, changed)`, `RadioButton(text, group, changed)` | Pass a boolean to the checkbox callback. A shared list groups radio buttons, whose callback receives the chosen caption. |
| `Layout(vertical, padding, margin, align)` | `apply(rect, [(item, extent), ...])` divides spare space among zero extents. Use False for horizontal layout, center or stretch for cross-axis alignment. Assign `rect` directly for fixed placement. |
| `TextField(text)`, `TextArea(text)` | Single- or multiline buffer. Forward keys with `edit(key, clipboard, shift)` and pointer positions with `locate(x, y, extend)`. `move` changes insertion point and `selection()` returns ordered indices. |
| `ListView(rect, items, select, row=30)`, `Menu` | Callback receives the row index and double-click flag. Set `index` for highlighting. |
| `MenuBar(rect, actions)` | Supply pairs of captions and zero-argument callbacks. |
| `Scrollbar(rect, position, maximum, changed)` | Clicking or dragging chooses an integer position. |
| `ProgressBar(rect, value, maximum)`, `Separator(rect)` | Draw a bounded bar or rule. |
| `Window.ask(title, callback, value=None)` | Open a confirmation Dialog, or supply a string to edit and pass to the callback. `message(text)` opens a MessageBox. |
| `desktop.clipboard` | Read `text` and `changes`. Use `set(text)` or `clear()` to write. |

Window routing processes a dialog or menu first. Controls use `hit` and `bubble`
to offer events to enabled ancestors until handled. Direct child buttons support
Tab traversal. For dynamic toolbars, call `self.button` while painting. It rebuilds
a clickable region on each draw. Complex inputs such as the editor implement
`key` and `pointer` explicitly. See the [example](application-development.md).
