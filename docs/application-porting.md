# Open-source application strategy

PyInit, PyShell, PyCoreutils and all eight graphical applications are independent
Python implementations. Conventional tools including GNOME Terminal, Nautilus,
Gedit, htop and desktop preferences informed their tasks and interaction patterns.
No upstream application code, binaries, themes or Linux desktop services are
bundled. About and Calculator use the same PyGUI interfaces as the other apps.

The runtime is pinned CPython 3.13.5. PyOS includes separately attributed font
masks, a text console bitmap font and linked bootstrap components. See
[third-party notices](../THIRD_PARTY_NOTICES.md) for sources and licenses.

For a new port, map upstream OS, library, process and privilege assumptions to
the actual [PyOS API](application-api.md). Check memory limits and required native dependencies.
Record source, revision, license, local changes and required notices for any
reuse. Test behavior on the actual guest. Translation between languages does
not remove license obligations. Start with a [small graphical app](application-development.md).
