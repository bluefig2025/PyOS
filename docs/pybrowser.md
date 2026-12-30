# PyBrowser on PyOS 26.0

Networking is enabled by default. The Windows launcher runs all desktop apps as guest root for testing. Use `Launch-PyOS.bat --user` for regular browsing. Use `.\Launch-PyOS.bat --offline` for a disconnected session. Use the live ISO or a new installation from this build. Existing installed disks retain their original application files.

Open **PyBrowser** from the dock or Apps. You can also run `pybrowser https://example.com/` in PyTerminal. Open an HTML file in PyFiles to read it offline.

| Task | Shortcut |
|---|---|
| Enter a URL or search | Ctrl+L |
| Open or close a tab | Ctrl+T or Ctrl+W |
| Go back or forward | Ctrl+[ or Ctrl+] |
| Reload | Ctrl+R |
| Toggle the text reader in this tab | Ctrl+Shift+R |
| Find in page | Ctrl+F |
| Bookmark a web page | Ctrl+D |
| View bookmarks or history | Ctrl+B or Ctrl+H |

**Tools → Settings** changes the homepage and search engine. The default `pybrowser://start` page opens offline. DuckDuckGo uses its HTML endpoint in reader mode. Bookmarks and settings live in the guest home directory.

## What runs

HTTP and HTTPS pages open in a PySide6 QWebEngineView on the X desktop. Chromium and its helper run as native ELF processes under PyKernel. The default Qt profile handles web content. The OS image contains the engine, its resources, the English locale, NSS and TLS dependencies. No host browser, Windows installer or companion system is required. The first page takes longer to load while the engine starts. Allocate 2816 MiB of RAM for the QEMU guest. The default launchers do this automatically.

JavaScript, decoded images and muted VP8 WebM playback are covered by the guest test. Rendering is software-based. V8 runs JavaScript in interpreter mode to preserve the kernel's ban on writable executable memory. Script-heavy sites may be slower and WebAssembly is unavailable. Audio output, H.264/AAC, DRM playback, extensions, WebGL and compatibility with individual streaming services are not guaranteed. File upload is disabled. Reader mode uses the guest HTTP client and a constrained HTML subset with a 1 MiB page limit. Local HTML stays in that reader so local scripts cannot run.

## Experimental isolation

In a root desktop session, PyBrowser runs its main window, settings, bookmarks and local reader as guest root. Chromium refuses root when sandboxing is enabled. A separate Qt helper drops its groups and all root IDs before importing Qt. It runs WebEngine as UID 1000 and embeds each page in the parent window over X11. The two processes exchange navigation events over a private socket. The helper uses the regular user profile. X11 clients share a display, so this is a testing setup. Avoid attaching a personal home disk. In a regular desktop session the browser uses the original in-process Qt view.

The renderer runs in a separate address space. Qt WebEngine installs a classic BPF seccomp filter through the PyKernel syscall broker. The broker supports the filter operations used by this build and fails closed on unhandled actions. PyKernel creates separate network and System V IPC namespaces for children of QtWebEngineProcess. The renderer uses inherited broker channels. New Internet sockets are unavailable there. The browser process retains guest network access.

The full Linux namespace sandbox is unavailable, including Linux user and PID namespaces. Chromium can warn about this during startup even when renderer filtering is active. PyKernel does not claim Linux sandbox parity. Use a disposable VM with no personal disk for testing. Avoid sensitive accounts and untrusted downloads. The browser does not pass sandbox-disabling or certificate-bypass flags.

## Porting notes

The supplied Inno Setup package contained PyInstaller bytecode and assets for six Python modules. No original Python source files were present. Navigation controls, selected settings methods, project identity and the icon came from that build. A comparison of the recompiled methods against CPython 3.13 bytecode found twelve matching function bodies, including both toolbars. The main window, networking, rendering and profile storage were adapted for PyOS.

- `runtime/apps/browser_navigation.py` contains the recovered navigation and find controls, search providers and internal addresses.
- `runtime/apps/pybrowser.py` owns the Qt window, tabs, history, profile and worker results.
- `runtime/apps/browser_reader.py` handles URLs, responses and the HTML subset.
- `runtime/apps/pybrowser.png` and `graphics/browser_icon.py` use frames of the supplied ICO.

The port uses Linux PySide6 and Qt WebEngine libraries. The Windows password vault, default-browser registration and privileged WebChannel integrations are excluded.

## Tests

Run these commands from the Debian build directory after rebuilding the image.

```sh
python3 tests/desktop/test_browser.py
BOOT_TIMEOUT=180 python3 tests/desktop/webengine.py
BROWSER_HTTPS=1 BOOT_TIMEOUT=180 python3 tests/desktop/browser.py
BOOT_TIMEOUT=180 python3 tests/desktop/unix_runtime.py
```

The WebEngine test needs ffmpeg on the build machine. It serves an isolated fixture on loopback and checks a 100,000-iteration JavaScript calculation, a decoded PNG pixel, distinct video timestamps, two concurrent tabs and active renderer restrictions. Set `BROWSER_INSTALLED=1` to test a scratch copy of the installed image. The reader regression test uses temporary storage and can check public HTTPS with `BROWSER_HTTPS=1`.
