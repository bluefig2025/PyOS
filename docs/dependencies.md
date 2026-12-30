# Dependency provenance

[dependencies.lock](../dependencies.lock) controls the downloader. Each entry records the URL, version, architecture, SHA-256, first profile needing it, ingestion method, dependency information and license or notice location. The 54 full-profile downloads comprise source archives, Debian binaries and wheels. `tools/dependencies.py` verifies existing files every build and downloads to temporary files before publication. It rejects missing or altered assets in offline mode. Never replace a digest just to silence a failure.

[debian13.lock](../debian13.lock) records the 367 packages of the clean Debian build container with the repository hashes, version, dependencies and copyright locations. It is a reference inventory, not an enforced package snapshot. `scripts/deps.sh` uses APT's signed repositories. The actual host inventory is recorded in `/licenses/host-packages.txt` on the ISO. Compare environments when investigating ABI or library drift. Container base images and the host package set can change independently of the download lock.

| Input | Integration and modifications |
|---|---|
| CPython 3.13.5 | `runtime/cpython/build.sh` selects static modules and musl for the frozen interpreter. The configure multiarch check is adapted to x86-64 musl. `runtime/apps/freethread.sh` builds a separate shared t ABI |
| musl 1.2.5 | Native build wrapper and separate guest libc. `runtime/cpython/libc.sh` redirects syscalls and excludes incompatible thread/TLS entry assembly |
| lwIP 2.2.1 | Compiled from source using `runtime/net/lwipopts.h` and the PyOS adapter |
| GCC, binutils, GNU-EFI, xorriso, mtools and dosfstools | Host compilation, linking and media creation |
| glibc, loader, Python, X.Org, Mesa, Qt, OpenSSL, codecs, compression and fonts | Imported from Debian packages by `runtime/apps/bundle.py`. Uses the native amd64 dependency closure and selected assets |
| PySide6, Shiboken, Qt WebEngine, Chromium-related libraries and plugins | Extracted locked packages plus required system libraries. No separate Chromium source build |
| pip, packaging and extension wheels | Copied for the matching guest ABI. Imported binaries are not patched in place |

Use `make OFFLINE=1` after a successful online build. `make cache-clean` removes only a marked PyOS cache. Local build tools and guest package management have separate roles. QEMU, OVMF, GDB, gdisk, filesystem checkers and media fixture tools are optional test dependencies.

Review [third-party notices](../THIRD_PARTY_NOTICES.md) and the ISO's `/licenses` directory before redistribution. Preserve original notices, obtain corresponding sources and address relinking obligations for the actual package versions. This development build does not constitute a complete redistribution bundle.
