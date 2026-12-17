# Applications

Launch identifiers work in PyShell and PyTerminal. From text they start a session
with the requested window. In a session they open an additional window.

| Command | Operation |
|---|---|
| `pyterminal` | Execute PyShell commands, RAM and persistent scripts and interactive CPython 3.13.5. Up/Down recalls commands, Page Up/Down scrolls, Ctrl+L clears and Ctrl+D leaves the REPL. |
| `pyfiles` | Browse from `/` or use Places to jump to Home, Root, Temporary, Volumes, Devices or System. Double-click to enter a directory or edit a file. Back, Next, Up and Refresh update the listing. Select a row for Open, Rename, Copy, Move, Delete or Info. |
| `pyedit` | Create, open, edit and save plain text with line numbers. Ctrl+N/O/S and Ctrl+Shift+S invoke New, Open, Save and Save As. Enter accepts paths. File, Edit and Help expose menus or help. |
| `pytop` | Inspect physical, native and GC allocation, graphics payload, windows, frame counts and drops. Select a PID to end a process or reap its status. Up/Down scrolls. User CPU samples come from timer interrupts. |
| `pysettings` | Select wallpaper, solid color, application theme, pointer speed and color, terminal palette and calendar uptime. The display line reports the boot mode. |
| `pycalculator` | Use buttons or type decimal arithmetic and Enter. C clears and Backspace removes a character. The parser applies precedence and truncates products and quotients toward zero to six places. No eval, parentheses or exponent syntax. |
| `pydisk` | Select controllers’ disks and partitions, inspect layout, driver and capacity, refresh, mount read-only or unmount. Open from PyFiles with Disks. |
| `about` | View PyOS version and build profile, CPU vendor, architecture, runtime, available physical RAM, display geometry and credits. |

## A shared file workflow

1. In PyEdit type `print(6*7)`. Press Ctrl+S and append `demo.py` to `/home/user/`.
2. In PyFiles enter `home` then `user`. Refresh if already there. Double-click
   `demo.py` to inspect its saved contents in a second editor.
3. Run `cat /home/user/demo.py` and `python /home/user/demo.py` in PyTerminal.
   The second command prints `42`. Try `mkdir /home/user/projects` and refresh PyFiles.
4. File manager operations accept a name relative to the displayed folder or
   an absolute path. Existing destinations are rejected. Delete asks for confirmation.
   Directory removal requires an empty directory. Copy, Move and Rename target regular files.

PyEdit supports arrows, Home/End, Shift selection, pointer dragging, Ctrl+A,
Ctrl+C/X/V and Ctrl+Z/Y with up to 32 undo snapshots. Documents are plain text.
The session clipboard stays inside the guest. PyTerminal copies selected input
or the output buffer with Ctrl+Shift+C and pastes with Ctrl+V or Ctrl+Shift+V.
Ctrl+C cancels pending input or stops a foreground Python process.

Each terminal keeps its own environment, working directory, 64-entry history,
24,576-character output tail and REPL globals. During dispatch the shared VFS
temporarily adopts the terminal directory. Each [Python interpreter](processes.md) runs in its own user process.
Each built-in desktop window owns a separate interpreter. PyEdit accepts
60,000 UTF-8 bytes per document and stores edit deltas for undo.
The shell behind PyTerminal remains privileged.

`/etc/desktop.conf` contains seven space-separated zero-based choices in the
order displayed by Settings. Invalid values fall back to defaults at startup.
Choose Solid to see the background color preference. Preferences also survive a reboot with the same writable [PyOS data disk](persistent-storage-guide.md). [PyTop measurements](procfs.md) include IRQs, DMA and storage counters.
