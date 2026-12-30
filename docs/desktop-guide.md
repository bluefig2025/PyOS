# Using PyDesktop

## Running X applications

The [full desktop runs on X.Org](x-desktop.md). Open PyTerminal and type
`xclock` or `python3 -m pulse` to launch a client on the current desktop.

## Qt desktop

Full images open Qt applications from the existing launcher, dock and shell.
The system controls and desktop frame retain their PyOS appearance. Applications
use Qt's default look. For scripting, see the [application guide](application-runtime.md).

- **Settings** has searchable Appearance, Display, Mouse, Network, Storage and System pages. Apply commits wallpaper, pointer, and calendar changes. Preferences survive shutdown with a writable home disk.
- **PyTerminal** runs a shell on a PTY. The Windows launcher starts every X application as guest root for testing. Add `--user` for ordinary privileges. Use Ctrl+D to leave Python.
- **PyEdit** opens and saves the path in its top field. A modified document prompts before closing.
- **PyFiles** opens a folder or text file with Open. The name field sets a destination for Copy, Rename and New folder.
- **PyTop** lists tasks and CPU masks. **PyDisk** displays volume and controller information. **Calculator**, **About** and **Fingerprint** are Qt clients too.

## Small image reference

The following controls describe the fallback clients in `APPS=0` builds. For the current window controls see the [X guide](x-desktop.md).


On Windows double-click `Launch-PyOS.bat`. On Debian or WSL use `python3 tools/run.py`.
Click inside QEMU to send input. Ctrl+Alt+G releases the mouse in the Windows SDL display.
If the host intercepts a shortcut, use the panel, dock or window controls.

![PyOS app search and dock](screenshots/desktop-launcher.png)

## Find an app

Click **PyOS** in the top left, click the grid on the dock or press **Super**.
Type part of a name, category or description. Use the arrow keys to move between
matches, Enter to open the selected app and Escape to dismiss the launcher.
Launcher entries open new windows. Hover over the dock for app names.

A short mark under an icon shows that the app is open on this workspace.
A longer blue mark identifies the focused app. Click the icon to focus or
restore it. Click again to minimize a single window or cycle between several
windows of the same app. A number on the icon shows the group size.

## Arrange windows

| Action | Controls |
|---|---|
| Choose a workspace | Click 1–4 on the top panel or press Ctrl+Alt+Left or Right. A dot marks a workspace with open windows. |
| Move the focused window to another workspace | Hold Ctrl+Alt+Shift and press Left or Right. |
| Switch windows here | Alt+Tab or Alt+Shift+Tab, or click an exposed window. |
| Tile a window | Alt+Left or Alt+Right, or drag its title to a side edge. Wide apps keep their minimum width and can overlap on small displays. |
| Maximize | Alt+Up or drag the title to the top. Double-click the title or click the square to toggle. |
| Restore or minimize | Alt+Down restores a maximized or tiled window. On a floating window it minimizes. The dash always minimizes. |
| Move or resize | Drag the title or the lower-right grip. Restore a maximized window first. |
| Close | Click × or press Alt+F4. Confirm discarding modified text with Enter, or cancel with Escape. |
| Quick actions | Right-click empty wallpaper. Escape closes a menu, dialog or error. |

![Editor and terminal tiled on workspace 1](screenshots/desktop-workspaces.png)

The four workspaces share a clipboard, filesystem and an eight-window limit.
The front window on the current workspace receives keyboard input. Switching
workspaces keeps documents open. Built-in windows each have an independent user PID. Ending one from PyTop discards its unsaved edits. [Python programs](processes.md) run independently.

## Panel and appearance

Click the date for the current month and optional uptime. The clock starts from
firmware time and advances with the guest timer. Without valid firmware time,
it falls back to uptime when enabled. The memory percentage opens PyTop.
Click the gear to open PySettings. Select **Flow** for the new wallpaper or
choose Twilight, Aurora or Solid. Existing saved wallpaper choices are preserved.

The default display is 1024×768. For extra space try
`.\Launch-PyOS.bat --resolution 1280x800` or `python3 tools/run.py --resolution 1280x800`.
Other supported choices are 800x600, 1280x720 and 1920x1080. The firmware selects
a mode during boot. Controls use fixed pixel sizes.

## Save and exit

Save work under `/home/user` on a [writable data volume](persistent-storage-guide.md).
RAM files disappear on reset. Use the top-right power button and **Shut down**
to flush storage. The Windows launcher keeps QEMU open on reboot. The live root home `/users/root` is in RAM.

**Exit desktop** or `logout` closes windows, clears the clipboard and returns
to the text console. Files in RAM survive this transition. Run `startdesktop`
to return. Use `--text` for a windowed console or `--serial` for headless text.
During graphical sessions COM1 accepts single-line commands such as `desktop-info`.
Use PyTerminal for interactive Python.

See [applications](graphical-applications.md) and the [gallery](screenshots/README.md).
