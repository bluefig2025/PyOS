# X.Org graphics performance on PyOS 26.0

The X root is captured with MIT-SHM. XDamage tracks visible changes. The bridge atomically obtains a region, clips to the server geometry and usually packs the damaged bounds into shared memory. When two to eight separated rectangles cover much less than their combined bounding box, the primary desktop can transfer the individual regions through syscall 602. This avoids copying a large gap between distant updates. More complicated damage falls back to one rectangle. Cursor shape and motion can take a separate XFixes path. Full capture is still necessary at startup and on some display changes.

The bridge backs off from 10 to 20 ms between service iterations after twelve quiet passes. Input and capture reset that backoff. PyWM and ordinary Qt clients still render in software. Safe graphics selects a plain background, keeps GOP and disables runtime resolution switching. Normal QEMU VGA boots retain the Settings preview and automatic revert.

Over the KVM movement probe, the median transfer remained 34,096,768 bytes. During resize the median dropped from 4,130,240 to 3,285,184 bytes. Presentation rates were 18.38 to 18.35 per second for movement and 21.11 to 20.20 for resize. The four-second idle transfer stayed at 622,592 bytes. Lower transfer volume did not guarantee higher frame rate. See [the workload definition](performance.md) for timing limits. The figures below are for earlier implementations and should not be compared directly.

## Historical 0.3.1 compositor

The [desktop update](desktop-update-0.3.1.md) covers the earlier workload.
At 1024×768 the guest presented 160 frames in 3,280 ms of motion during
the 200-event drag test, or **48.78 FPS**. The minimum presentation interval
is 16 ms with a 10 ms PIT tick. A desktop with no windows or menus open
used 6,574,352 bytes of surface payloads. These measurements exclude host
display latency. The previous measurements below describe the older renderer.

## Historical 0.2.0 environment

Measured on the clean 0.2.0 development build with QEMU 10.0.13, Q35, OVMF,
KVM, one virtual CPU and 512 MiB RAM on Debian 13.6 in WSL2. The guest reported
1024×768 BGR, stride 1024. This experiment used QMP relative motion and a
headless QEMU display. It does not measure the host window refresh rate.

## Drag workload

`tests/desktop/stress.py` holds the left button on a terminal title bar and sends
200 relative moves in repeated sweeps, spaced about 15 ms apart. Guest frames
advanced from 36 to 143 while the PIT advanced from 3,730 to 7,000 ms.
**107 frames / 3.27 guest seconds = 32.72 FPS**. The 30 ms pacing interval
coalesces several moves per frame. The guest presented 110 regions and copied
126,403,520 bytes in that interval. A full framebuffer is 3,145,728 bytes.

Across the first 143 frames, including app startup and closure, the guest
reported 140 ms total render time, a 90 ms maximum and 979 µs derived mean.
The PIT advances in 10 ms steps. The mean is a ratio of coarse counters.
Recorded presentation time was 0 ms, so individual copies were below detectable
resolution in this sample. This does not imply zero cost or reliable
microsecond timing. Drag throughput is more useful than that mean.

## Stress and idle evidence

The workload opened and closed apps in 12 cycles, stacked four windows, dragged a terminal
and resized it eight times, checked 144 typed
characters during mouse activity, edited a 42,000-character file to 42,006,
alternated themes eight times, restarted the desktop five times and sent
400 more pointer moves. Every measured restart returned to the initial
6,504,448 bytes of live graphics buffers. A 660×425 terminal added 1,122,000 bytes.
The native post-bootstrap page counter remained zero from start to finish.

| Measurement | Initial | Before idle | After idle |
|---|---:|---:|---:|
| Live surface payload, bytes | 6,504,448 | 6,504,448 | 6,504,448 |
| Heap sample after collection, bytes | 6,595,552 | 6,641,920 | 6,641,920 |
| Collections since boot | 1 | 8 | 9 |
| Total GC time, ms | 0 | 10 | 10 |
| Largest sampled GC pause, ms | 0 | 10 | 10 |
| Dropped controller bytes | 0 | 0 | 0 |

The 46,368-byte increase before idle includes retained state such as the edited
RAM file. These samples do not establish the absence of leaks. The last session
ran idle for **180.03 host seconds**, with 180,030 ms of guest time. Frames
went from 56 to 236 and regions from 107 to 287. Another 38,338,560 bytes were
written, exactly 180 updates of the 1024×52 uptime panel. Heap samples matched.
No unexpected traceback, panic, deadlock, packet errors or guest queue drops
were observed in this run. Frame and input event counts reset on desktop restart.

An earlier single-batch QMP test delivered eight of 24 key pairs despite no guest
ring overflow. The passing test uses 24 groups of six key pairs and checks the
actual input line for all 144 characters. Unpaced synthetic bursts remain a
known limitation. These are short virtual-machine tests with no physical
hardware or multi-hour endurance claim.

The measured counters appear in `build/validation-0.2.0/stress.log` and the
serial trace in `boot-stress.log` in the same directory. Repeat with
`IDLE_SECONDS=180 python3 tests/desktop/stress.py` after building.
