# Testing PyOS 26.0

Start with the [build instructions](../BUILDING.md). Tests use scratch images in temporary directories, QEMU serial sockets, QMP and real guest execution. Use a Linux filesystem. For the broader suites install test dependencies independently of compilation. To test an existing 26.0 release ISO without rebuilding it, run the Python scripts directly. For Make targets set `BUILD_TYPE=release` to keep the release configuration.

~~~sh
sudo apt-get install qemu-system-x86 ovmf gdisk e2fsprogs dosfstools mtools xorriso gdb ffmpeg python3-pil
make test test-graphics test-input test-storage test-ext2
python3 tests/desktop/test_browser.py
make test-boot test-hardware
python3 tests/boot/usb_files.py
BOOT_TIMEOUT=180 python3 tests/boot/test_boot.py --all
~~~

`make test` exercises host units and the C allocator, boot ABI and framebuffer checks. `test-boot` verifies the selected profile, runtime build metadata, diagnostics and services. `test-hardware` exercises firmware menu input, recovery, protected storage, RAM after media ejection, USB keyboard and mouse, NVMe and SDHCI. The extended boot suite intentionally panics disposable guests. Never attach personal disks to these tests.

The full-image USB file test removes the QEMU boot override, builds a temporary GPT/FAT32 volume and deliberately omits the kernel on its first boot. It checks the menu, the on-screen failure and the changed framebuffer. A second boot with the extracted kernel and application files checks the protected RAM desktop. A third boot disables the PIT and uses a test-only EFI application to reserve one page at 80 MiB before launching the shipped loader. It checks kernel relocation, the local APIC interrupt count on vector 51, protected X startup and panic symbol lookup. This exercises OVMF and an extracted layout. Physical firmware and Rufus itself are outside the test.

## Additional full-image checks

~~~sh
python3 tests/desktop/live_iso.py
python3 tests/desktop/ide_iso.py
python3 tests/desktop/reboot.py
python3 tests/desktop/app_accounts.py
python3 tests/desktop/system_files.py
python3 tests/desktop/resolution.py
make test-unix test-browser
BROWSER_ROOT=1 python3 tests/desktop/webengine.py
make test-storage-guest test-persistence test-installer
make test-pyinit test-system-tools test-login
make test-stress IDLE_SECONDS=60
python3 tests/desktop/live_stress.py
make installed
BROWSER_INSTALLED=1 python3 tests/desktop/webengine.py
~~~

The WebEngine fixture serves local JavaScript, a PNG and a generated WebM test pattern. It checks decoded frames, two tabs, UID 1000 for renderer processes, namespace objects, no-new-privileges and filters. It does not certify the sandbox against hostile sites. `tests/desktop/browser.py` checks navigation, local files and persistence. External network checks are separate. Run guest suites sequentially when collecting time-sensitive measurements.

The install test creates a blank virtual disk, exercises the UI, reboots it independently and verifies the full GPT root partition with `e2fsck -fn` and `debugfs`. The 256 MiB storage test checks both rejection of a process under memory pressure and heap exhaustion in the frozen interpreter. All written media are disposable.

## Reading results

Guest serial logs and selected captures live in `build/`. Do not infer success solely from the appearance of a desktop. Check command output, exit status, the current build ID, the newest serial log and the persistence or pixel assertions relevant to the issue. `BOOT_TIMEOUT` controls guest startup waits. `ACCEL=tcg` is useful for software emulation and takes longer. See [recorded results](performance.md) and [debugging](debugging.md).

## Validation record for build 20261225T014803Z-3cdfc3efa2

The Windows and Debian outputs were checked against the same SHA-256. The clean Debian container's earlier cold build took 87.920 seconds at ten jobs. The final offline rebuild used eight jobs after a notice update and a source-edit test. It took 16.820 seconds after cleaning. An application-only rebuild took 4.627 seconds and the final no-op took 0.118 seconds. The cold and final builds had different IDs.

The host run passed 26 unit, eight graphics, four input, 17 storage and five browser tests, the native checks and the ext2 interoperability suite. The full extended boot run passed 451 checks. Boot smoke checks passed for all four profiles, a minimal debug image with an explicit build ID and a full release-mode image. GDB reached the native kernel entry. Firmware tests covered menu selection, arrows, edits, timeout, invalid options, the installer UI without disks, insufficient memory, USB input, protected storage and application startup after optical ejection.

Other passing runs included legacy IDE, demand-loaded USB/CD, two-CPU KVM, Windows WHPX process restarts, TCG resets, root and ordinary app accounts, Unix/PTY permissions, free-threaded Python, native packages, PyInit, services, login, Qt, desktop mode changes and rollback, PyFiles system traversal, browser fixtures, scratch storage, full-media handling, NVMe and SDHCI. The graphical installer test verified the installed disk independently with GPT inspection, e2fsck and debugfs. An earlier development build also passed the installed WebEngine fixture.

The classic desktop completed its 60-second idle stress check. A separate five-cycle RAM/USB run repeatedly opened PyFiles and PyBrowser, dragged, resized, closed, wrote and read a temporary file and checked device allocations. After every cycle there were seven application processes, seven threads, 33 descriptors and zero remaining renderers. Supervisor heap stayed at 26,267,648 bytes. Allocated physical memory rose from 223,215,616 to 228,372,480 bytes by cycle three and remained there for the final two cycles. This short run cannot rule out long-term growth.

Resolved failures included a loader copy issue, an empty timestamp passed to FAT tools, an incorrectly formatted EFI volume for the installer, and a missing timing field in the installed reader. Three tests also needed updates. They now distinguish process allocation refusal from an in-process MemoryError, extract the complete GPT root instead of a fixed 574 MiB prefix, and compare PyFiles with BUILD.TXT extracted from the actual ISO. Each affected check passed on rerun. Native in-process WHPX reset remains unresolved. Physical boot, native Ubuntu, physical eMMC, integrated Chromebook input and long-duration soak tests remain unverified.

## Release checks

`dist/PyOS-26.0-x86_64.iso` is 786,692,096 bytes. Its SHA-256 is `f3133e12c3880a3ea1d9911a77e2edbc87471bb3846ca17102e297aaf05bc2ea`. The published image was booted from the Windows output path using both native media access and full RAM mode. The existing persistent home file was hashed before and after testing and remained unchanged. There was no existing installed image in the data directory. All guest writes used disposable test images.

For individual checks beyond the Make targets run the following after boot smoke tests. Use `BOOT_TIMEOUT=180` when running under software emulation.

~~~sh
python3 tests/desktop/apps.py
python3 tests/desktop/xmain.py
python3 tests/desktop/qt_desktop.py
python3 tests/desktop/init_guest.py
python3 tests/storage/units.py
python3 tests/desktop/signin.py
python3 tests/desktop/system_tools.py
PYOS_CLASSIC=1 python3 tests/desktop/processes.py
PYOS_CLASSIC=1 python3 tests/desktop/multicore.py
PYOS_CLASSIC=1 python3 tests/storage/persistence.py
python3 tests/integration/test_debug.py
~~~

The GDB test needs the matching unstripped kernel under the selected `BUILD_DIR` and the same profile and build type. For performance measurements see [the comparison table](performance.md). For first hardware tests see [the protected boot procedure](chromebook-boot.md).
