# Contributing to PyOS

Start with [a clean build](BUILDING.md). Reproduce the change on a disposable VM and record the profile, `/proc/build`, firmware, memory, CPU count and acceleration. Include a short reproducer and the precise test command. Test a failure path as well as success.

* For drivers, follow [the resource and lifetime rules](docs/drivers.md). Treat a PCI match as discovery until the device actually works.
* For system calls, check both valid requests and invalid user pointers. Keep error values and descriptor ownership consistent with [the ABI guide](docs/syscalls.md).
* For applications, use [the application guide](docs/applications.md). Keep default Qt styling, the regular-user path and browser isolation.
* For dependencies, document version, URL, hash, licensing, purpose and patch set. Review notices on the resulting ISO. Keep credentials, private keys, VM images and generated files outside source inputs.
* For performance work, record the comparison case before editing code. Include repeated measurements and any regressions.

Run `make test test-graphics test-input test-storage test-ext2` and the relevant [guest tests](docs/testing.md). Label QEMU evidence separately from physical observations. Do not change the version as part of an unrelated feature or fix.
