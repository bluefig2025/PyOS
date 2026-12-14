# PyOS 0.1.0 — Development release

Independent UEFI x86-64 boot with a separate native ELF kernel and embedded
MicroPython v1.24.1 at `ecfdd5d6f9be971852003c2049600dc7b3e2a838`.
Python-first kernel services include RAM VFS, cooperative tasks, logging, keyboard
translation, framebuffer policy, PyInit, PyShell, 24 utilities and application APIs.
Native code supplies memory/interrupt/runtime bootstrap and bounded hardware access.

Artifacts: GPT/FAT32 raw disk image, El Torito UEFI ISO and ELF with debug symbols.
Boots and runtime commands are tested in QEMU Q35 with OVMF, KVM and TCG. See
`docs/implementation-report.md` for executed evidence, environment and hashes.

All applications share ring-0 privilege and interpreter state. Storage is RAM-only.
No process isolation, persistent disk driver, networking, floats or desktop.
See `docs/known-limitations.md`, LICENSE and THIRD_PARTY_NOTICES.md before reuse.
