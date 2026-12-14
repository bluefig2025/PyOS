# Using PyDesktop

Boot the disk with `python3 tools/run.py` or the ISO with `python3 tools/run.py --iso`.
QEMU must have a working display for interactive graphics. Click inside it to
send relative mouse input. Ctrl+Alt releases the QEMU grab on typical GTK displays.

| Action | How |
|---|---|
| Start an application | Open PyOS at lower left or press Super, then click an entry. Double-clicking a desktop icon also works. |
| Switch | Click an exposed window, select its taskbar entry or press Alt+Tab. |
| Move or resize | Drag the title bar or lower-right grip. Restore a maximized window first. |
| Minimize or restore | Click the dash or the active taskbar entry. Click a dimmed entry to restore. |
| Maximize or restore geometry | Click the square or overlapping squares on the title bar. |
| Close | Click × or press Alt+F4. Confirm discarding modified text with Enter, or cancel with Escape. |
| Open shortcuts | Right-click empty wallpaper. Escape dismisses menus, dialogs and errors. |
| Get a text console | Choose System → Exit desktop or issue `logout`. Use `startdesktop` to return. |
| End the VM | System → Shut down or Reboot. QEMU exits on either with this launcher. |

The bottom panel shows actual windows and optional uptime. The uptime display
gives way to tabs when seven or more windows are open. Up to eight windows may
be open if heap space permits. Switching to text closes all windows and clears
the clipboard. Files and preferences survive that transition. Changes in RAM disappear at reset. A writable [data disk](persistent-storage-guide.md) retains home files and supported preferences. Save before exiting even when a file is already open in another app.

Start directly in text with `python3 tools/run.py --text` or use `--serial` for
headless text. During a desktop session COM1 accepts single-line shell commands,
including `desktop-info`. Use a PyTerminal window for interactive Python.
Normal log traffic stays off the graphical display. Fatal CPU faults halt the
guest and report diagnostic registers over serial.

See [applications](graphical-applications.md) and [screenshots](screenshots/README.md).
