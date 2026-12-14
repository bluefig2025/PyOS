# Upstream attribution registry

First-party PyOS code is MIT licensed. Utility behavior is independently implemented;
no Bash, GNU Coreutils, Linux, systemd, or BusyBox implementation is incorporated.
Those names identify future compatibility goals, not linked dependencies.

| Component | Upstream | Revision / package | License | Use |
|---|---|---|---|---|
| MicroPython | https://github.com/micropython/micropython | `ecfdd5d6f9be971852003c2049600dc7b3e2a838` (v1.24.1 commit) | MIT; individual files retain their notices | Runtime, GC, compiler, string primitives, printf, x64 register scanner; linked into kernel |
| GNU-EFI | https://sourceforge.net/projects/gnu-efi/ | Debian `3.0.18-1+deb13u1` | BSD-2-Clause Intel and BSD-3-Clause HP for linked x86-64 components; full per-file registry retained | Linked EFI loader only; preserve bundled upstream notices |
| font8x8 basic | https://github.com/dhepper/font8x8 | `8e279d2d864e79128e96188a6b9526cfa3fbfef9` | Public domain (upstream declaration, based on public-domain VGA fonts) | Embedded basic 128-character font, `drivers/font.py` |
| GCC libgcc | https://gcc.gnu.org/ | Debian GCC 14.2.0 | GPLv3 with GCC Runtime Library Exception 3.1 | Toolchain may link integer arithmetic support |

MicroPython's license is preserved at `runtime/micropython/LICENSE` and copied
to `dist/licenses` during packaging. GNU-EFI's Debian copyright registry and
the GCC runtime exception are also copied there from the build environment.
The EFI loader and kernel are separate binaries. QEMU, OVMF, xorriso, mtools,
dosfstools and gdisk are host build/test dependencies, not PyOS runtime services;
the release images do not redistribute OVMF or QEMU.

When adding dependencies, record the exact revision, license, modifications and
distribution obligations here. Rewriting GPL-derived source in Python does not
remove its license obligations. Do not infer license compatibility from language.
