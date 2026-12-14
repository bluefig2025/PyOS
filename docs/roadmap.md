# Roadmap

0.1.0 established UEFI boot, PyKernel, the MicroPython runtime, RAM storage,
PyInit and PyShell. 0.2.0 adds the software desktop and seven applications.

## Recommended 0.3.0 milestone

Make documents and preferences survive reboot on a dedicated QEMU data image.
First add a bounded block interface with explicit ownership and read-only tests.
Then add a filesystem mount separate from the EFI boot partition, write and
recovery tests, and a clear distinction between temporary and persistent paths
in PyFiles and PyEdit. Keep RAM-only boot available. Prioritize graceful memory
pressure handling, input burst diagnostics and longer automated desktop runs
alongside that work.

Later goals include finer memory mappings, isolation, additional input devices,
better text coverage and scheduler accounting. These remain future work.
