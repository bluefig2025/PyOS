# Diagnosing a failed boot

Start with `python3 tools/run.py --serial --offline` and use `PYOS_BOOT_OPTIONS="verbose hardware_probe"` for the hardware inventory. The console is privileged. Keep it local. For a graphical problem, use `safe_graphics` or the text menu and then `startdesktop`. In PyShell inspect `dmesg`, `cat /proc/build`, `cat /proc/cmdline`, `pyhardware --json` and `pyperf boot`.

| Last visible stage | What to check |
|---|---|
| Firmware only | UEFI x86-64 support, ISO boot order and firmware signature policy |
| UEFI bootstrap | ELF allocation at 64 MiB, GOP, media availability and memory-map diagnostics |
| PyKernel or CPython | Last native marker, fault address, register dump, kernel stack and any Python traceback |
| PyShell without apps | `/proc/iso`, `pyhardware --storage`, selected profile and RAM fallback message |
| PyInit or X | `pyctl status`, `pyjournal`, GOP size, `pyperf graphics` and remaining memory |

Manual `panic` deliberately halts a disposable guest. A restart prompt is possible only on eligible recoverable paths. Native faults and unsafe device state must stay halted. Collect the original console or serial text before cycling power. Never use the panic test with valuable mounted filesystems.

For source debugging run `make BUILD_TYPE=debug debug`. QEMU pauses on localhost port 1234. In another terminal run `gdb build/pyos-v1/full-debug/build/cp/kernel.elf`, then `target remote 127.0.0.1:1234`, `hbreak kernel_entry` and `continue`. Retain the unstripped ELF matching that exact image. Test serial and emulator logs are kept under `build/`.
