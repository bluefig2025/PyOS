# PyOS 26.0 on X.Org

![PyTerminal and Settings on the X root](screenshots/desktop-xmain.png)

The full image boots a local X.Org server on `:0` at the saved or firmware resolution.
The server is Xvfb running as a guest ELF process. PyWM reparents normal
clients, manages focus and workspaces, and uploads wallpaper, panel, dock,
menus and window decorations as X drawables. Python still supplies the
artwork, preferences and service policy. X handles clipping, stacking,
window content and input delivery. PyWM uses XDamage and MIT-SHM to read
the root when it changes. XFixes supplies the active pointer image and its
hotspot. Python composites the pointer onto the framebuffer and restores
the cached root. Pointer motion alone updates just the old and new
rectangles. XTEST delivers the guest keyboard and mouse. Rendering is
software-only, including Mesa softpipe GLX. No host X server is required.

## Screen resolution

On QEMU Standard VGA, open **Settings → Display**, choose **Screen resolution**
and click **Apply**. Your apps stay open. Click **Keep changes** within 15 seconds
to accept the preview. Click **Revert**, close Settings or let the timer run out
to return to the previous size. If the picture disappears, wait for the timer.

Available sizes are 800×600, 1024×768, 1280×720, 1280×800, 1360×768,
1440×900, 1600×900 and 1920×1080. On other adapters and in the classic
desktop, the startup resolution is shown read-only.

Installed systems save the selection in `/etc/display.cfg`. Live systems
with a writable PyOS home disk restore it from `/home/display.cfg`. A live
session without a writable home disk keeps the selection in memory only.
The file records the original startup width and height followed by the
chosen width and height. Starting with a different firmware resolution
(for example `Launch-PyOS.bat --resolution 1280x720` from the default
1024×768) bypasses that preference.

Use Settings for mode changes. PyWM uses RandR to resize the existing X
screen, then PyOS changes the VGA mode, redraws the desktop, updates pointer
bounds and fits windows onto the new screen. Running an X utility directly
does not update the hardware framebuffer.

## Mouse cursor

The desktop uses the X11 cursor font. The default is `left_ptr`, the black
arrow with a white outline. Open **Settings → Mouse → Desktop cursor**,
choose **Classic X** for `X_cursor` or **Gold** for a gold arrow, then
click **Apply**. Apps can choose their own pointers. Try the I-beam in
PyEdit, then hold the left or right button on the title bar to see the
move and resize shapes.

For a temporary change, run `xsetroot -cursor_name watch` in PyTerminal
and move over the wallpaper. Run `xsetroot -cursor_name left_ptr` to
restore the arrow. On display `:0` the named-cursor command asks PyWM
to own the cursor after the command exits. Other options go to Debian's
xsetroot. The PyShell command `desktop-info` reports the XFixes serial,
position, dimensions and hotspot. The display bridge accepts images up
to 512×512. If XFixes cannot read a cursor it keeps the last readable
shape and queries the pointer position separately.

## Try it

Press Super and type an app name. Press Ctrl+Alt+T to open a terminal.
Alt+Tab switches windows and Alt+F4 requests close. Drag a title bar to
move a window or drag the title bar with the right button to resize it.
Alt+Left and Alt+Right tile a window. Alt+Down restores or minimizes.
Switch workspaces with the numbered panel buttons or Ctrl+Alt+Left/Right.

PyTerminal opens a PTY and runs `/bin/sh -i`. The Windows launcher requests a guest root X session for testing. All apps use UID and GID 0, including PyBrowser and apps opened from PyFiles or PyTerminal. The terminal window shows **PyTerminal (root)**. Home shortcuts and new documents use `/users/root`. The installer still requires an explicit target disk. Use `Launch-PyOS.bat --user` for the ordinary X desktop (UID 1000), which is also the default on standalone media. The trusted PyShell console remains privileged. Only use root on a trusted guest.

Run `reboot` or `systemctl reboot` as root to restart the VM. The power menu also offers **Reboot**. Use `poweroff` or `shutdown` to exit QEMU. Save your work first. Reboot clears the live RAM filesystem. Existing installed images keep the launcher behavior supported by their own guest code.

Run these commands
one at a time. Close a foreground X application to return to the shell.

```sh
id
tty
stty size
xdpyinfo | grep dimensions
xwininfo -root -tree
pysettings
qt
xclock
python3 -m pulse
```

The built-in applications use Qt's standard XCB plugin and default widgets.
`startx CLIENT` launches a client on the existing server. Bare `startx`
runs xclock. PyFiles and PyEdit use normal guest file descriptors. PyDisk
shows storage information. Use the trusted PyShell console for mounting,
hostname changes, account management, or deliberate panic tests.

## System files

PyFiles opens at the filesystem root. Choose **Home** for your documents,
**Config** for system settings or **PyOS source** for the Python modules
shipped with the image. Press Ctrl+L to enter a directory or a file path.
Use Ctrl+[ and Ctrl+] for history, Ctrl+Up for the parent folder, Alt+Home
for home, Ctrl+H for dotfiles and F5 to reload a directory. Select a file
to see its numeric owner, group and mode.

Try opening `/etc/os-release` or `/usr/src/pyos/kernel/vfs.py` in PyEdit.
For a writable copy, change the path to a new file under Home and
press Ctrl+S. PyEdit handles UTF-8 text up to 1 MiB. Use PyTerminal for
programs and device I/O.

The full build indexes the application pack as a read-only filesystem
called `systemfs`. Its mounts share storage, so their capacities in
`df` must not be added together. The RAM root merges live entries in
`/etc` and administrative scripts in `/bin` with the packaged files.
`/usr/bin` exposes the packaged commands from `/bin`. The optional
home disk remains the only persistent mount configured by the launcher.
The source tree is a build snapshot. Changes to a copy do not modify the
running kernel.

Try these commands in PyTerminal.

```sh
ls -la /usr/src/pyos/kernel
cat /etc/mtab
cat /proc/self/status
cat /sys/devices/system/cpu/online
```

Each native process sees its own `/proc/self` entries. A command such as
`cat /proc/self/status` shows the identity of the reader, here `cat`.
PyShell also supports `ls -la`, `stat` and `cat /proc/mounts`.
The trusted console has administrative access. PyFiles in the X desktop
runs as the desktop user and accesses files through guest system calls.
The read-only live system and optional FAT32 home are still subject to
the storage limitations below.

## Accounts and permissions

For PyShell use `Launch-PyOS.bat --text`, the serial console or **Exit desktop**.
PyShell is a trusted administrator interface. Only give console access to
trusted operators. It does not authenticate users. The launcher selects UID 0 for the X session by default. Use `--user` for UID 1000. A second account can run guest programs through `runas`.

```sh
groupadd staff
useradd alice staff
useradd bob staff
useradd visitor
runas alice sh -c 'umask 027; echo hello >/tmp/team; chgrp staff /tmp/team'
runas bob cat /tmp/team
runas visitor cat /tmp/team
runas alice sh -c 'id; pwd; echo private >note'
runas bob cat /users/alice/note
runas root ls -l /users/alice
```

Bob can read the group file. The visitor cannot. Alice's home starts at
mode 0700. `/tmp` is sticky. Accounts have private primary groups plus
optional supplementary groups. The kernel publishes passwd and group
entries, checks directory search and parent modification rights, enforces
owner/group/other bits, and restricts uid/gid changes, signals, Unix
socket connections and shared memory. Fork and exec retain credentials.
The boot archive is immutable even to guest root. Additional accounts,
their RAM homes, links and mode changes last for this boot. The optional
FAT32 home disk is a single-owner volume for UID 1000. It cannot store
Unix permissions. PyOS tracks mode changes in memory for the duration of a mount. No password login, persistent user database, ACLs,
setuid execution or independent graphical logins are included. X clients
on one display share input and screen access. Use trusted software.

## Terminal and file interfaces

`/dev/ptmx` creates a pair. `/dev/pts/N` identifies the slave and
`/dev/tty` resolves to the controlling terminal. The guest supports
canonical and raw input, echo, erase, EOF, foreground groups, interrupt
and stop characters, window-size changes, nonblocking I/O, readiness and
hangup. PyTerminal provides a plain text display with bounded scrollback.
Use Ctrl+Shift+C/V for clipboard access. Full ANSI emulation, all termios
flags, complete job control and persistent orphan processes remain open.

RAM files support hard links, symbolic links with bounded traversal,
open-unlink semantics, directory renames, timestamps, advisory record
locks and flock. The Linux x86-64 ABI is partial. The tests do not establish
POSIX conformance. Remaining work includes named FIFOs, descriptor passing,
comprehensive signal contexts and real-time queues, resource limit
enforcement, wider filesystem semantics and a conformance suite.

## Verification and recovery

Run `make test-unix` for account, terminal and syscall tests. Run
`make test-apps` for application and X tests, and `make test-desktop-boot`
for display modes. `tests/desktop/xmain.py` checks the X tree, input from
QEMU, a file created from the terminal, native and Qt clients, workspace
switching, account isolation, cursor changes, edge clipping, framebuffer
restoration and session restart. The X capture is saved
under `dist/screenshots`. `tests/desktop/permissions.py` exercises real
guest executables and checks both successful and denied operations.
The previous Qt framebuffer bridge is available with `--legacy` on Windows
or `PYOS_LEGACY=1 python3 tools/run.py`. Small images use the classic desktop.
