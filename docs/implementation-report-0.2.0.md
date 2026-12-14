# PyOS 0.2.0 — Graphical Desktop Update

**Release result** — The clean x86-64 build booted from both the GPT disk and
UEFI ISO, ran PyDesktop in the guest, returned to PyShell and passed the
regression, interaction and stability suites. This is a QEMU development release.
Files and settings are volatile. Applications share one privileged interpreter.

![PyEdit and PyTerminal in the running guest](screenshots/desktop-multiple-windows.png)

## Provenance and scope

The historical revisions in this report refer to the original Debian build repository.
The Windows source repository has its own Git history.
The original 0.1.0 revision `7105246` is marked `pyos-0.1.0-baseline`. Baseline
artifact hashes, 16 unit tests, native tests, 318 guest checks and GDB were
verified before the desktop changes. Development took approximately 24 minutes
of active sessions across December 13–14, 2026, excluding the pause between
sessions. The clean build and validation ran from 14:38:15 to 14:42:39 Central
on December 14, including eight seconds for image construction.

| Milestone | Canonical Git revision |
|---|---|
| Boot modes, IRQ12, checked surfaces and glyph resources | `0c3e297` |
| Session, compositor, toolkit and seven applications | `690425d` |
| Tests, registry split and release targets | `7785b9b` |
| Exact clean build and validated code | `e1e6105fefe8e41e570ab506aaecf9e6aa6236d3` |
| Documentation and screenshot gallery | `4e4c98fb254ae7e40a6294dc82084d165600a3ae` |
| Final report and release tree | `82b66a449ed52dedde298792a699a2c83c56a564` |

The original release added only documentation and captured PNGs after validation.
`dist/BUILD-INFO.txt` records the build revision, compiler, packages, runtime
and flags. The port uses unmodified MicroPython commit
`ecfdd5d6f9be971852003c2049600dc7b3e2a838`, GNU-EFI and GCC 14.2.0.
DejaVu coverage masks and the console font are bundled with their notices.
The seven apps and procedural artwork were implemented independently.

## Implementation

- `graphics/` implements PyGraphics primitives, fonts, measurement and clipping.
  `desktop/compositor.py` caches wallpaper and panel surfaces, composites
  damaged regions into a backbuffer and presents them directly to GOP.
  Each window owns a GC-managed buffer. The kernel reserves 64 MiB for the heap.
- `pyinput/` combines Set 1 keyboard decoding and signed PS/2 mouse motion,
  button changes, time-based double clicks and capture. Native IRQs only queue
  tagged bytes. Python drains them between scheduler passes.
- `desktop/session.py` manages focus, stacking, raising, moving, resizing,
  minimizing, restoring, maximizing, switching and closing. The desktop owns
  framebuffer output until logout. Serial diagnostics and the RAM VFS remain live.
- `gui/` implements reusable widgets, layouts, menus, dialogs and a text clipboard.
  `applications/registry.py` describes real launchable entries. PyTerminal uses
  PyShell, PyFiles browses and modifies RAM files, and PyEdit saves text and Python.
  PyTop reads live scheduler and allocation counters. PySettings changes rendering
  and input preferences. Calculator parses fixed-point arithmetic. About PyOS
  reads runtime, CPU, display, build and memory information.
- `tests/desktop/` covers policies and QMP integration. `tools/` stages resources,
  constructs boot media, launches QEMU and records validation evidence.

See the [desktop guide](desktop-guide.md), [applications](graphical-applications.md),
[graphics architecture](graphics-architecture.md), [input subsystem](input-subsystem.md),
[window manager](window-manager.md) and [PyGUI API](pygui-api.md).

## Python-first audit

`python3 tools/audit.py` counted tracked source plus generated C and headers from
the clean build. First-party runtime Python accounts for **73.0% of physical
lines and 73.4% of bytes** among first-party Python, C and assembly. Counts include
comments and blank lines. Tools, tests, staged Python copies, generated font data
and upstream sources do not contribute to that percentage.

Source | Files | Physical lines | Bytes
---|---:|---:|---:
Build and test scripts (including native tests) | 24 | 1645 | 67302
First-party Assembly | 1 | 110 | 1333
First-party C (including headers) | 12 | 1093 | 37973
First-party Python | 35 | 3246 | 108628
Generated C and headers | 15 | 51719 | 1795953
Generated font resources | 2 | 391 | 171046
Third-party MicroPython source | 3733 | 595155 | 22435025

Python subsets | Files | Physical lines | Bytes
---|---:|---:|---:
Graphical applications | 6 | 670 | 23615
PyCompositor | 1 | 190 | 7323
PyDesktop | 3 | 591 | 20982
PyGUI | 2 | 599 | 19866
PyGraphics | 1 | 166 | 4880
PyInput | 2 | 176 | 5572

The second table subdivides runtime Python. PyInput includes the existing
keyboard decoder. PyCompositor covers the compositor module. PyDesktop includes
session management, artwork and registration hooks. The upstream line counts
include tracked MicroPython C, headers, assembly and Python across ports, only
a subset of which is linked. The audit excludes documentation and binary images.

### Native changes

| Source | Reason |
|---|---|
| `boot/uefi/main.c` and `hal/include/boot.h` | Read fw_cfg, choose and validate GOP mode while firmware services exist, reserve the larger heap, pass text preference in the 104-byte ABI |
| `hal/x86_64/interrupts/entry.S` | Enter vector 44 through the register-saving IRQ path |
| `hal/x86_64/platform/hal.c` and `hal/include/hal.h` | Initialize and acknowledge the auxiliary device, configure PIC routing and queue tagged bytes before the VM runs |
| `runtime/ports/pyos/pixels.h` | Validate borrowed buffers, fill, blit, blend glyph coverage, convert channels and copy rows at native speed. Expose the native input queue to the VM |
| `runtime/ports/pyos/main.c` and `module.c` | Time actual GC inside the collector and register the checked hardware, graphics and diagnostic calls |

## Rebuild and validation

The test checkout was a fresh local clone at `/home/wsl/PyOS-020-validation`.
It used the existing pinned Git objects without copying build outputs.

```sh
git clone --local /home/wsl/PyOS /home/wsl/PyOS-020-validation
cd /home/wsl/PyOS-020-validation
git -c protocol.file.allow=always -c submodule.runtime/micropython.url=/home/wsl/PyOS/runtime/micropython submodule update --init runtime/micropython
make JOBS=6 image
IDLE_SECONDS=180 python3 tools/report.py
sgdisk --verify dist/PyOS-0.2.0-x86_64.img
xorriso -indev dist/PyOS-0.2.0-x86_64.iso -report_el_torito plain
```

For another run choose a fresh clone directory or use `IDLE_SECONDS=180 make release`
in an initialized checkout. The [build guide](build-guide.md) lists prerequisites.
The runner executed the following checks on Q35, OVMF, 512 MiB, one vCPU,
KVM by default and explicit TCG cases.

| Command | Observed outcome |
|---|---|
| `make test test-graphics test-input` | 16 original Python, seven graphics/toolkit/calculator and four input tests passed. Native ABI, map, allocator, reservations and framebuffer bounds passed. |
| `python3 tests/boot/test_boot.py --all` | 318 checks across eight boots passed, including text disk and ISO, PS/2, shell, files, GC, shutdown, TCG reset and divide, invalid opcode, protection, page and double fault diagnostics. |
| `python3 tests/integration/test_debug.py` | GDB resumed firmware and stopped at kernel_entry with symbols. |
| `python3 tests/desktop/modes.py` | Six graphical boots passed. ISO at 1024×768, disk at 800×600, 1280×720, 1280×800 and 1920×1080, plus TCG disk at 1024×768. |
| `python3 tests/desktop/interactive.py --screenshots` | 119 counted command and framebuffer checks passed plus geometry, pixel and state assertions. |
| `IDLE_SECONDS=180 python3 tests/desktop/stress.py` | Passed interaction and 180.03 seconds of idle observation. |
| `sha256sum -c SHA256SUMS` and `sha256sum -c SCREENSHOTS.sha256` from dist | All three binaries and 11 screenshots matched in WSL and on Windows. |

The interactive test used actual mouse and keyboard events, guest state queries
and direct framebuffer reads. It created and saved `demo.py`, located it through
PyFiles, reopened it, verified the file with PyShell and ran it from PyTerminal.
It checked output including `42`, canceled and confirmed unsaved changes, exercised
file operations, verified monitor updates and checked the theme in pixels and RAM.

An additional recovery probe injected a ZeroDivisionError into Calculator's
update callback. The failed window was removed, PyTerminal still ran version,
and the System menu restored text mode. The first automation pass missed the
Exit desktop row. After correcting the click position the full probe passed.
The retained script runs as `PYTHONPATH=tests/desktop python3 build/validation-0.2.0/recovery.py`.
Its intentional traceback is confined to the separate recovery log.

### Performance and stability

During 200 drag movements, 107 frames were presented over 3.27 guest seconds,
**32.72 FPS**. A 10 ms PIT limits timing precision. The first 143 frames had
a measured 90 ms maximum. The stress run included 12 launch/close cycles, four
overlapping windows, eight resizes, 144 typed characters, a 42,006-character
edited document, eight theme changes, five session restarts and 400 rapid moves.

Live graphics buffers returned to 6,504,448 bytes. The post-bootstrap physical
allocator stayed at zero bytes. Collected heap samples were 6,595,552 bytes at
startup and 6,641,920 bytes both before and after idle, including the retained
RAM document. Idle produced exactly 180 panel updates. No unexpected exception,
kernel crash, hang, guest queue overflow or mouse packet error was seen in the
passing stress run. This is limited evidence from a VM. See [timing data and
method](graphics-performance.md) and `build/validation-0.2.0/` for raw logs.

An earlier stale-shadow defect was corrected by invalidating complete window
extents. The work area after closure now matches the initial pixels byte for
byte. All [11 guest screenshots](screenshots/README.md) were visually checked for
readability, clipping, overlapping windows, color, controls, cursor placement,
stray console output and trails. They were captured with QMP and encoded losslessly.

## Release files

Media are under `/home/wsl/PyOS/dist` and `E:\Code\PyOS\dist`. GPT verification
found no errors and the ISO contains a bootable UEFI El Torito entry at LBA 34.

| File | Bytes | SHA-256 |
|---|---:|---|
| `PyOS-0.2.0-x86_64.elf` | 4,373,888 | `884df247db2ca3a90de78c5100fbee31cfcfdec545ed1d2e7ec9edadfb1e9d9a` |
| `PyOS-0.2.0-x86_64.img` | 83,886,080 | `235eef0a8d03dbd5a4c6d11ff6e1c449efdf0a4f8bc8b64183e717851fa87c7d` |
| `PyOS-0.2.0-x86_64.iso` | 72,007,680 | `67cd8fed3e1254e936a75846c0b1c8337447de37a865fdeee28c20d6c55324fd` |

The Windows mirror retains its independent Git history, attributes and existing
root MIT copyright notice. The built media and `dist/LICENSE` carry the canonical
WSL notice. The upstream submodule checkout remains in Linux. Prior 0.1.0
binaries remain in dist, with their metadata under `dist/0.1.0/`. Their original
SHA-256 values were rechecked from both locations.

## Launch on Windows

Use the [native Windows launcher](../Launch-PyOS.bat) with the disk in `dist`.
See the [quick start](../README.md#run-on-windows) for details.

## Remaining issues and next milestone

A single QMP burst of 24 complete key pairs delivered eight during an exploratory
test, with no guest queue drops. Paced six-pair batches delivered all 144
characters. Unpaced synthetic input can lose keys. The release uses three
mouse buttons without a wheel, ASCII glyphs, opaque software windows, fixed
boot resolution and at most eight windows subject to heap availability.
Non-cooperative code can stall the entire privileged runtime. No physical
hardware or persistent storage was tested. See [limitations](known-limitations.md).

The recommended next milestone is persistent documents and settings on a
separate QEMU data image, with read-only mounting and recovery tests before
enabling writes. See the [roadmap](roadmap.md).
