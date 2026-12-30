# Build system

The Makefile delegates build stages to `tools/build.py`. Source roots are located from that script. The coordinator works under `BUILD_DIR/pyos-v1/PROFILE-BUILD_TYPE` with symlinks back to selected source trees. It needs a filesystem with Unix symlinks, file locks and executable permissions. The staged `build` directory holds configuration, frozen modules, the unstripped kernel, application archive, loader and license material.

1. Check the host, directories and options. Derive source fingerprints from selected paths and file contents, independent of version control.
2. Verify cached downloads, fetch missing inputs and build the musl, CPython and free-threaded toolchains. These are keyed separately from desktop sources. Serialize shared preparation with a file lock.
3. Freeze Python sources using the matching interpreter, compile native components, link the kernel, retain panic symbols and build `BOOTX64.EFI`.
4. For application profiles, extract the selected packages, assemble the guest libraries, local signed package repository, immutable Python bytecode and readable sources. Generate sorted file extents.
5. Create a FAT32 EFI partition with the kernel and index. Author ISO9660, El Torito and GPT, then replace the requested output atomically from temporary storage on that filesystem.

## Incremental behavior

Each stage records a key after success. Identical work keeps the ISO and ID. Changing an application module repacks the archive and ISO. The kernel, loader and toolchains are reused when their inputs match. Kernel edits can also trigger archive assembly because the guest ships readable source and build metadata. A kernel invalidation still freezes and relinks the whole kernel. The system does not perform object-level incremental compilation everywhere.

The build host package inventory is conservative. Installing even an unrelated package can cause a toolchain cache miss. Keep a stable environment for repeated work. Use separate distribution directories for concurrent builds or different profiles. Do not edit or share a live build tree between source copies.

## Changes from the earlier workflow

The former release workflow coupled media creation, installed and data disk templates, a Windows archive, source manifests, checksums, reports, screenshots and local mirroring. Only ISO assembly is on the default path. `make release` is an ISO alias. `tools/report.py` is an explicit test runner. `tools/package_windows.py` needs an explicit new archive pathname. The former WSL sync entry point has no file operations. The Windows launcher reads an ISO or an existing installation directly. No test, upload or host configuration runs as part of `make`.

See [dependencies](dependencies.md), [reproduction limits](reproducible-builds.md) and [build commands](../BUILDING.md).
