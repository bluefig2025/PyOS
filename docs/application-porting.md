# Open-source application strategy

0.1.0 focuses on independently written PyInit, PyShell and PyCoreutils. Future
names below are roadmap targets, not implemented apps or compatibility claims:

| Upstream inspiration | PyOS target | Principal dependency gap |
|---|---|---|
| GNU Coreutils | PyCoreutils | POSIX descriptors, metadata and process model |
| Bash | PyShell | Jobs, fork/exec, signals, pipes and POSIX expansion |
| Nano | PyNano | Terminal control and persistent files |
| htop | PyTop | Process accounting and isolation |
| systemd | PyInit | Services, IPC, privilege and dependency lifecycle |
| APT | PyPkg | Persistent storage, networking, signatures and transactions |
| NetworkManager | PyNetwork | Network drivers, stack and configuration |
| Nautilus | PyFiles | Persistent VFS and graphical widgets |
| GNOME Terminal | PyTerminal | PTY/terminal emulator and GUI |
| Gedit | PyEdit | Text widgets and storage |
| Mutter | PyCompositor | Graphics, windows, input and buffer ownership |
| GNOME Shell | PyDesktop | Compositor, GUI toolkit and application lifecycle |

For each effort: study upstream architecture and license; enumerate Linux/POSIX,
libc, GTK/Qt and CPython dependencies; map capabilities to actual PyOS APIs; choose
a direct port or independent reimplementation; implement mainly in Python; preserve
required notices; add behavioral tests; publish unsupported features. Add revision,
license and incorporated-source provenance to `THIRD_PARTY_NOTICES.md` before
shipping. Translation of GPL source retains license obligations. Independently
implemented behavior must not be represented as the upstream implementation.

MicroPython does not automatically run CPython apps. Large libraries may require
missing modules, floats, memory or threading, and native binaries require a future
ABI/loader. Start with small text utilities whose actual dependencies fit this
release; do not create empty application packages as evidence of progress.
