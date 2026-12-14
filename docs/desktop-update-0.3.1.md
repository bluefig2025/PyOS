# PyOS 0.3.1 · PyDesktop

The new desktop runs inside the x86-64 guest. PyDesktop manages four workspaces,
a searchable launcher, a floating dock, a calendar and a status panel. PyGUI
applications share a software compositor. There is no X11 server or GPU driver.

![Application search in a live QEMU guest](screenshots/desktop-launcher.png)

Click PyOS or press Super and type an app name. Use Alt+Left and Alt+Right to
tile, Ctrl+Alt+Left or Right to switch workspaces and Shift with that shortcut
to bring a window along. The Windows launcher accepts `--resolution 1280x800`.
Existing preferences remain valid. Choose Flow in PySettings for the new wallpaper.

![Editing and running the same script on workspace one](screenshots/desktop-workspaces.png)

## Rendering

The compositor retains surfaces and draws changed regions in stacking order.
An opaque interior can cover the entire update, allowing it to skip layers below
that window. Native drawing handles antialiased corners, borders, shadows and
premultiplied icons. Python describes the wallpaper curves and caches the result.
The panel clock reads firmware time at startup and advances using PIT ticks.
The clock can drift. The display mode stays fixed until reboot.

## Validation on 14 December 2026

The clean Linux build used source `22ef7a3`, MicroPython `ecfdd5d6` and GCC 14.2.
The test guest ran Q35 with OVMF on QEMU 10.0.13. The standard configuration
uses one virtual CPU and 512 MiB of RAM. Run `IDLE_SECONDS=60 make release`
with the pinned runtime submodule initialized to repeat the main suite.

| Area | Observations |
|---|---|
| Host and boot | 43 Python unit tests, native checks, 318 guest boot checks and a GDB breakpoint at kernel entry passed. |
| Modes | Graphical ISO and disk boots passed. Modes covered 800×600, 1024×768, 1280×720, 1280×800 and 1920×1080, with a separate TCG run at 1024×768. |
| Desktop | 119 interaction checks and 52 shell checks passed. The latter cover search, focus, workspace transfer, tiling, running a saved script, calendar, panel shortcuts, the Places sidebar and invalid drawing buffers or gradient order. |
| Compatibility | Separate disposable sessions loaded the previous Solid, Pine and Dark choices at 800×600 and 1280×800, then selected Flow and tiled PyFiles and PyTerminal. |
| Storage | VirtIO and AHCI host byte comparisons, 150 Unix and storage checks, full media and low memory recovery, and 39 then 89 checks on two persistence boots passed. |
| Rendering | The guest presented 160 frames during 3.28 seconds of dragging at 1024×768, or 48.78 FPS. The count measures guest presentation with a 10 ms timer. Host refresh, physical hardware and long-term stability remain unmeasured. |
| Stress | After movement, resizing, a 144-character input burst in paced batches, eight theme changes and five session restarts, a 60.03-second idle period produced one 155,648-byte panel update. Surface payloads stayed at 6,574,352 bytes. The final post-GC heap sample was 64 bytes larger. The guest reported zero input drops and zero mouse errors. |
| Windows | The extracted ZIP launched responsive QEMU windows with a fresh VirtIO disk, AHCI under TCG, read-only VirtIO and a 1280×800 RAM session. A repeat creation attempt refused to overwrite the test disk. Accelerated startups logged an interrupt vector 0 warning and still reached the desktop. |

Both GPT images passed verification. The ISO had a UEFI El Torito entry.
The four build artifacts, all 19 framebuffer captures and the Windows ZIP
matched their SHA-256 manifests in both local copies. The Windows tests used
temporary files. Existing home data was left untouched.
