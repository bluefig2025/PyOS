# PyOS 0.2.0 — Graphical Desktop Update

PyOS boots to PyDesktop on x86-64 UEFI Q35. The default display request is 1024×768.
Use the PyOS button to launch PyTerminal, PyFiles, PyEdit, PyTop, PySettings,
Calculator or About PyOS. Double-clicking a desktop icon also launches an app.

- PyGraphics draws to memory. PyCompositor updates changed areas of the GOP framebuffer.
- PyInput combines PS/2 keyboard and three-button mouse input. Drag the title bar to move a window and the lower-right corner to resize it.
- PyGUI supplies controls, layouts, menus, dialogs and a shared plain-text clipboard.
- Use System → Exit desktop to return to PyShell. Run startdesktop to resume with the same RAM files. Use tools/run.py --serial for headless text boot.

**Files and preferences disappear at reboot.** All code shares one privileged,
cooperative MicroPython runtime. Run only trusted programs in a disposable VM.
The desktop uses software rendering, ASCII glyphs and a fixed boot resolution.
The reference build retains debug symbols and requires unsigned UEFI boot.
See docs/desktop-guide.md, docs/known-limitations.md and docs/desktop-testing.md.
