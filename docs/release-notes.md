# PyOS 26.0 · Development build

The development version remains `26.0` across builds. Use the source revision in `dist/BUILD-INFO.txt` and artifact checksums to distinguish builds.

PyDesktop includes four workspaces, a searchable launcher and a floating application dock. The boot image stays read-only. Use QEMU Q35 with two CPUs and 1536 MiB of memory.

## CPython 3.13.5

The supervisor, applications, workers, shell scripts and REPL now run CPython. Try `python -V`, `python -m demo` after saving `/home/user/demo.py`, or `python -c "import math; print(math.pi)"`. The port adds floating-point support, standard-library modules and imports from guest files. Extra private memory is committed on demand. The [application runtime](application-runtime.md) adds `python3` with dynamic linking, threads, pip, outbound networking and a PySide6 Qt Widgets bridge. Try `qt`. Networking requires `--network`.

## First launch

Extract the complete Windows release ZIP. Install QEMU with SDL and EDK2. Run `.\Launch-PyOS.bat --create-data` once in PowerShell to create `data\home.img`. Later launches reuse it. On Debian run `python3 tools/data_disk.py` once and `python3 tools/run.py --data-disk data/home.img` to boot. With no data disk the desktop and shell use RAM.

Save documents under `/home/user`. Verify the mount with `mount` and use `shutdown` or the power menu → Shut down before closing the VM. Back up the data image while the VM is off. Never share a writable image between VMs.

## Kernel and process management

- `panic` deliberately halts the kernel and prints the reason, registers and native call trace over the current display. Fatal Python exceptions also show their traceback. Save work first. When offered, F5 restarts the kernel inside the running VM and Esc halts it permanently. Processes and RAM files do not survive. Native faults and unsafe storage states stay halted.

- Normal `python` commands, scripts launched through PATH and interactive Python use private ring 3 CPython 3.13.5 processes. The hardware timer preempts busy programs. All eight graphical applications run in separate user processes. The compositor and shell services remain privileged.
- Start a background command with `spawn -c "while True: pass"`. Use `ps`, `output PID`, `kill PID` and `wait PID`. PyTop can also end and reap jobs.
- Each process has private page tables, an interpreter heap, a guarded stack and bounded input and output. Exit, kill and ordinary user faults release its allocation. The scheduler supports 32 slots and up to eight xAPIC CPUs. Use `Launch-PyOS.bat --cpus 4` or `CPUS=4 make run`. See `cat /proc/cpuinfo` for per-CPU ticks.
- Keyboard and pointer decoding plus VirtIO and AHCI protocol work run in two protected driver processes. The kernel retains hardware transport, register access and DMA ownership.
- Compatibility change for Python programs — isolated scripts have `open`, `fd` and a small `os` module. Writes are confined to `/home/user` and `/tmp`. Raw hardware and supervisor imports remain unavailable. The explicit `kpython` command grants kernel privileges and is only for trusted diagnostics.

## Desktop features

- Click PyOS or press Super to search. Select a workspace by number or use Ctrl+Alt+Left or Right. Hold Shift to bring the active window along.
- Use Alt+Left or Right to tile a window, Alt+Up to maximize and Alt+Down to restore or minimize. Double-click a title bar to toggle maximization.
- Click the date to open the calendar. The gear opens PySettings. Choose Flow for the new wallpaper. Existing saved choices keep their meaning.
- PyFiles gains a Places sidebar. PyEdit shows line numbers. PyTerminal colors command prompts in scrollback.
- The CPU compositor adds antialiased corners, soft shadows and icons with transparency. It skips covered layers when a changed rectangle fits within a window. Applications still use the native PyGUI API. This release has no X11 protocol or GPU acceleration.
- Choose a wider display at boot with `.\Launch-PyOS.bat --resolution 1280x800`. The default stays 1024×768.

## Storage and hardware from 0.3.0

- PyDriver records ownership and probe failures. PyACPI and PyPCI discover firmware tables, PCI functions and bridges. Q35 can use IOAPIC and AHCI MSI.
- VirtIO Block and SATA AHCI transfer sectors via DMA. PyBlock supports read-only disks, a small write-through cache, flush and bounded partition devices.
- PyFS mounts FAT32, DevFS, SysFS and ProcFS over a RAM root. PyShell supports file redirection, sequential pipelines, Python scripts and storage administration.
- PyDisk displays real controllers and volumes and can mount them read-only. PyFiles and PyEdit use mounted storage. PySettings and hostname changes can survive a restart. PyTop reports device activity.

## Boundaries

Tested in QEMU. Use only trusted code and disposable or backed-up virtual media. A trusted supervisor still hosts the desktop and privileged commands. The FAT driver limits files and individual FAT copies to 4 MiB each. It supports printable ASCII names and has no journal. Power loss can corrupt a volume. There is no physical installation, account separation or complete POSIX ABI.
