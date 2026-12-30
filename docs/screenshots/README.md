# PyOS 26.0 guest captures

These 1024×768 images came from a live QEMU framebuffer during desktop, storage and kernel tests.
## Primary X.Org desktop

![Qt settings and an interactive Unix PTY](desktop-xmain.png)

## Earlier nested X.Org sessions

![X.Org with two native X clients](desktop-xorg.png)
![X.Org on Windows](desktop-xorg-windows.png)
![GLX software rendering](desktop-xorg-glx.png)
![PySide6 via the XCB platform plugin](desktop-xorg-qt.png)

## Qt desktop

The first two captures show the Windows ZIP running in native Windows QEMU. The other Qt and X11 captures come from the same build running under QEMU in Debian.

![Settings on Windows](desktop-qt-settings-windows.png)
![Searching Settings for mouse](desktop-qt-search-windows.png)
![Settings on the default desktop](desktop-qt-settings.png)
![Network status](desktop-qt-network.png)
![Terminal](desktop-qt-terminal.png)
![Editor](desktop-qt-editor.png)
![Files](desktop-qt-pyfiles.png)
![System monitor](desktop-qt-pytop.png)
![Disk](desktop-qt-pydisk.png)
![Calculator](desktop-qt-pycalculator.png)
![About](desktop-qt-about.png)
![Two top-level windows in one process](desktop-qt-multiple.png)
![Native Xlib client](desktop-x11.png)
![Fingerprint using Qt defaults](desktop-qt.png)

## Classic clients, diagnostics and earlier captures

The classic clients are available in the smaller `APPS=0` build. Some archived captures show earlier builds of 26.0.

![Clean desktop](desktop-clean.png)
![Application launcher](desktop-launcher.png)
![Tiled editor and terminal](desktop-workspaces.png)
![Calendar on workspace two](desktop-calendar.png)
![PyTerminal running PyShell](desktop-terminal.png)
![CPython 3.13.5 in PyTerminal](desktop-cpython.png)
![Fingerprint after keyboard input on native Windows QEMU](desktop-qt-windows.png)
![Maximized terminal after a Python expression](desktop-maximized-window.png)
![PyEdit above PyTerminal](desktop-multiple-windows.png)
![PyFiles browsing RAM storage](desktop-files.png)
![Script reopened from PyFiles](desktop-editor.png)
![Preempted processes in PyTop](desktop-processes.png)
![PyTop showing memory and cooperative tasks](desktop-system-monitor.png)
![Dark theme and Aurora wallpaper](desktop-settings.png)
![Calculator after mouse input](desktop-calculator.png)
![About PyOS](desktop-about.png)

## Two separate boots with one disk

![PyEdit saved a script into the FAT32 home](desktop-saved-script.png)
![First boot showing settings and script execution](desktop-persistence-boot1.png)
![Second boot browsing the saved document](desktop-persistent-files.png)
![Restored wallpaper, script output and lsblk](desktop-persistence-boot2.png)
![PyDisk inspecting the mounted GPT partition](desktop-disk.png)
![Hardware, DMA and storage measurements from PyTop](desktop-hardware.png)

## Kernel diagnostics

These captures come from the clean build's panic and fault tests in disposable VMs.

![Manual panic from PyTerminal](desktop-panic.png)
![Fatal Python traceback over PyFiles](desktop-panic-traceback.png)
![Native page fault with saved registers](desktop-panic-page.png)
