# PyOS 26.0 release notes

[Build and boot the live ISO](../README.md) · [Hardware support](hardware-compatibility.md) · [Known limitations](known-limitations.md)

26.0 brings a full-screen X.Org desktop, Qt applications, a Chromium-based browser and a Unix-style userspace to PyKernel. The recommended environment is QEMU Q35 with x86-64 UEFI. Use disposable virtual media while testing.

## Changes for the release

- The panel checks the clock, battery and memory indicator once per second and redraws when the displayed values change. Moving windows no longer refreshes the whole dock. The X display bridge skips unchanged spans inside damaged areas.
- The kernel reads adjacent application data in batches on QEMU Q35. Normal system calls unpack only the registers they need. Filtered calls keep their full register view.
- The [Chromebook guide](chromebook-boot.md) covers touch input, battery readings, wireless diagnostics and experimental USB Ethernet. Built-in Wi-Fi cannot join networks yet.
- `make release` selects the optimized build. The full image is `dist/PyOS-26.0-x86_64.iso`. Check `/etc/os-release` inside PyTerminal for its build ID.

## Verified image

The full x86-64 ISO built for this release has build ID `20261230T210336Z-d527393537`. Its SHA-256 is `1527773c88f331f7f4d245485b484b22d4e3c1216943dd797ce14349bcff9112`. A local rebuild can produce a different ID and digest. See [reproducibility](reproducible-builds.md).

QEMU tests covered optical and extracted USB boot, X.Org window management, cursor and touch input, resolution changes, simulated battery readings, USB Ethernet, permissions and five repeated desktop workloads. The classic desktop multicore suite passed on one, four and eight virtual CPUs with KVM and four with TCG. PyBrowser passed a local two-tab test with JavaScript, PNG decoding and WebM playback. See [test instructions](testing.md) and [performance measurements](performance.md).

## Desktop and applications

The Windows launcher now opens the X desktop with every application running as guest root for testing. Use `--user` for a regular desktop. The `reboot` command and Power menu restart the VM in place. Shut down exits QEMU.

[PyBrowser](pybrowser.md) now runs Qt WebEngine and Chromium renderer processes directly on PyKernel. Web pages support JavaScript, images and WebM video. The optional reader handles local HTML. QEMU networking is enabled by default. Pass `--offline` for a disconnected VM.

[Display settings](x-desktop.md#screen-resolution) now preview eight screen sizes on QEMU Standard VGA. The desktop stays open and reverts automatically after 15 seconds unless you confirm.

[Installed system guide](installed-system.md) · PyOS 26.0 now supports a writable ext2 root, PyInit as PID 1, service control, persistent logs and a signed local package repository. The live boot path still uses a RAM root.

PyDesktop includes four workspaces, a searchable launcher and a floating application dock. The live ISO stays read-only. Use QEMU Q35 with two CPUs and 2816 MiB of memory.

## Live media and responsiveness

The Windows launcher boots a read-only hybrid ISO and uses TCG by default.
WHPX is optional and can pause during reboot. The kernel reads application data on demand through ATAPI
or the experimental xHCI USB driver. The X11 bridge copies changed screen
regions. See [USB boot and testing](live-usb.md) for instructions and limits.

## Full-screen X desktop and Unix devices

X.Org starts on `:0`. PyWM manages the whole desktop, including native Qt
windows, the panel and dock. PyTerminal runs a shell on a PTY. Try `id`,
`tty`, `xclock` and `pysettings`. The trusted console adds `useradd`,
`groupadd` and `runas`. RAM files support ownership, directory permissions,
symlinks, locks and timestamps. Sessions and extra users are volatile.
Full POSIX conformance remains unverified. See `x-desktop.md`.

## Earlier Unix kernel and X.Org update

The full 26.0 build includes `python3t`, a GIL-disabled CPython 3.13.5,
and keeps `python3` for PySide6. The new `startx` command launches X.Org
inside the guest. MIT-SHM, XTEST, GLX with Mesa softpipe and Qt XCB run on
the new Unix socket, shared-memory and readiness interfaces. Try
`sh -c 'seq 1 21 | grep 1 | wc -l'`. The kernel also handles signal delivery,
process sessions, file links and position-independent reads and writes.
The larger full image includes X11 clients and the software graphics stack.

## CPython 3.13.5

The supervisor, applications, workers, shell scripts and REPL now run CPython. Try `python -V`, `python -m demo` after saving `/home/user/demo.py`, or `python -c "import math; print(math.pi)"`. The port adds floating-point support, standard-library modules and imports from guest files. Extra private memory is committed on demand. The [application runtime](application-runtime.md) adds `python3` with dynamic linking, threads, pip, outbound networking and a PySide6 Qt Widgets bridge. Try `qt`.

## Qt desktop and native applications

Every built-in app in the full image now uses default Qt Widgets. Try the searchable Settings pages, two top-level windows in a script, or `startx xclient` for the local Xlib demo. The runtime now dispatches threads across CPUs, loads compatible native wheels, starts child processes with pipes and supports outbound IPv6. See the [application guide](application-runtime.md) for boundaries and examples.

## First launch

Follow the [Windows instructions](../README.md#windows) for a temporary session. For persistent files, run `.\Launch-PyOS.bat --user --create-data` once in PowerShell to create `data\home.img`. Later launches with `--user` reuse it. On Debian run `python3 tools/data_disk.py` once and `python3 tools/run.py --data-disk data/home.img` to boot. With no data disk the desktop and shell use RAM.

Save documents under `/home/user`. Verify the mount with `mount` and use `shutdown` or the power menu → Shut down before closing the VM. Back up the data image while the VM is off. Never share a writable image between VMs.

## Kernel and process management

- `panic` deliberately halts the kernel and prints the reason, registers and native call trace over the current display. Fatal Python exceptions also show their traceback. Save work first. When offered, F5 restarts the kernel inside the running VM and Esc halts it permanently. Processes and RAM files do not survive. Native faults and unsafe storage states stay halted.

- Normal `python` commands, scripts launched through PATH and interactive Python use private ring 3 CPython 3.13.5 processes. The hardware timer preempts busy programs. All eight graphical applications run in separate user processes. The compositor and shell services remain privileged.
- Start a background command with `spawn -c "while True: pass"`. Use `ps`, `output PID`, `kill PID` and `wait PID`. PyTop can also end and reap jobs.
- Each process has private page tables, an interpreter heap, a guarded stack and bounded input and output. Exit, kill and ordinary user faults release its allocation. The scheduler supports 64 slots and up to eight xAPIC CPUs. Use `Launch-PyOS.bat --cpus 4` or `CPUS=4 make run`. See `cat /proc/cpuinfo` for per-CPU ticks.
- Keyboard and pointer decoding plus VirtIO and AHCI protocol work run in two protected driver processes. The kernel retains hardware transport, register access and DMA ownership.
- Compatibility change for Python programs — isolated scripts have `open`, `fd` and a small `os` module. Writes are confined to `/home/user` and `/tmp`. Raw hardware and supervisor imports remain unavailable. The explicit `kpython` command grants kernel privileges and is only for trusted diagnostics.

## Desktop features

- Click PyOS or press Super to search. Select a workspace by number or use Ctrl+Alt+Left or Right. Hold Shift to bring the active window along.
- Use Alt+Left or Right to tile a window, Alt+Up to maximize and Alt+Down to restore or minimize. Double-click a title bar to toggle maximization.
- Click the date to open the calendar. The gear opens PySettings. Choose Flow for the new wallpaper. Existing saved choices keep their meaning.
- PyFiles gains a Places sidebar. PyEdit shows line numbers. PyTerminal colors command prompts in scrollback.
- The CPU compositor adds antialiased corners, soft shadows and icons with transparency. It skips covered layers when a changed rectangle fits within a window. The classic fallback clients use PyGUI. Graphics are software-rendered.
- Choose a wider display at boot with `.\Launch-PyOS.bat --resolution 1280x800`. The default stays 1024×768.

## Storage and hardware from 0.3.0

- PyDriver records ownership and probe failures. PyACPI and PyPCI discover firmware tables, PCI functions and bridges. Q35 can use IOAPIC and AHCI MSI.
- VirtIO Block and SATA AHCI transfer sectors via DMA. PyBlock supports read-only disks, a small write-through cache, flush and bounded partition devices.
- PyFS mounts FAT32, DevFS, SysFS and ProcFS over a RAM root. PyShell supports file redirection, sequential pipelines, Python scripts and storage administration.
- PyDisk displays real controllers and volumes and can mount them read-only. PyFiles and PyEdit use mounted storage. PySettings and hostname changes can survive a restart. PyTop reports device activity.

## Boundaries

Use trusted code and disposable or backed-up virtual media. A trusted supervisor still hosts the desktop and privileged commands. Guest permissions do not restrict the administrator console. The FAT driver limits files and individual FAT copies to 4 MiB each. It supports printable ASCII names and has no journal. Power loss can corrupt a volume. Physical installation and complete POSIX compatibility remain unsupported.
