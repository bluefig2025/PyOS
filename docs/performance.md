# Performance results for PyOS 26.0

## 26.0 release measurements

The release moved about 95% fewer bytes to the framebuffer while dragging a terminal. With the desktop idle and the displayed clock and memory percentage unchanged, the median four-second sample had no framebuffer writes. The guest still polled for events and host CPU use stayed close to 5.5% of one core.

These are medians of three sequential fresh KVM boots per image using the [desktop benchmark](../tests/desktop/bench.py). The comparison includes both the source changes and the switch from development to release compilation. The figures apply to this QEMU setup. They do not predict Windows software emulation or Chromebook performance.

| Workload | Previous 26.0 build | 26.0 release |
| --- | ---: | ---: |
| Launch to desktop | 3.448 s | 3.201 s |
| PyFiles | 1.775 s | 1.494 s |
| PyEdit | 1.163 s | 1.159 s |
| PyTerminal | 1.172 s | 1.162 s |
| PyBrowser offline page | 2.741 s | 2.342 s |
| Optical read requests | 5,813 | 1,730 |
| Idle desktop writes in 4 seconds | 622,592 B | 0 B |
| Window drag writes | 34,102,528 B | 1,735,676 B |
| Window resize writes | 3,286,336 B | 31,552 B |
| Drag presentations per second | 19.08 | 22.02 |
| Resize presentations per second | 20.95 | 20.21 |
| Enter to observed file | 203 ms | 204 ms |
| Idle browser host CPU | 7.00% | 5.75% |

Q35 optical requests now combine up to four adjacent cache misses, so the read count measures commands, not the number of 64 KiB cache slots. The display bridge compares 32-pixel spans in memory before writing partial frames. The byte counts exclude reads and comparisons in RAM. Resize presentation rate dipped slightly despite the large drop in writes. The Enter probe barely changed.

Run `make BUILD_TYPE=release bench` three times with KVM available. The measured IDs were `20261230T205205Z-3779249918` and `20261230T210336Z-d527393537`. Rebuilds have their own IDs.

## Method and earlier 26.0 measurements

`tests/desktop/bench.py` launches a new Q35 guest from the live ISO, QEMU on Debian under WSL2, OVMF, 2816 MiB, two virtual CPUs, 1024×768 X desktop. It times from launch to the interactive shell and desktop markers, observes each application becoming the focused window, and closes it before the next. The browser opens the built-in offline page. Browser timing does not measure Internet page completion.

Host CPU usage is QEMU process CPU over four seconds divided by elapsed wall time, where 100% represents one host CPU. The Enter probe includes QMP key injection, serial checks and a 150 ms polling interval. Movement and resize use 20 paced pointer positions and the change in presentation counters. The results are observations of whole workloads, including host overhead. Compare medians of three new KVM guests per build and one TCG guest per build. Host filesystem caches were not flushed.

| Metric | Original KVM | Container control KVM | Final KVM | Original TCG | Final TCG |
|---|---:|---:|---:|---:|---:|
| Interactive desktop, s | 3.257 | 3.057 | 2.862 | 18.461 | 14.764 |
| PyFiles, s | 2.137 | 2.116 | 1.575 | 24.687 | 17.077 |
| PyEdit, s | 1.572 | 1.531 | 1.171 | 23.417 | 16.286 |
| PyTerminal, s | 1.563 | 1.554 | 1.156 | 24.283 | 16.811 |
| PyBrowser, s | 3.810 | 3.811 | 2.584 | 53.591 | 29.154 |
| Enter to observed file, ms | 207 | 194 | 200 | 735 | 590 |
| Idle host CPU, % | 5.75 | 5.50 | 4.75 | 69.24 | 58.99 |
| Browser idle host CPU, % | 6.75 | 6.75 | 5.25 | 76.24 | 75.74 |
| Drag presents per second | 18.38 | 19.27 | 18.35 | 10.21 | 10.21 |
| Resize presents per second | 21.11 | 21.11 | 20.20 | 12.86 | 15.74 |
| Archive reads | 8551 | 8545 | 5815 | 8551 | 5815 |
| End cache, MiB | 128 | 128 | 320 | 128 | 320 |

The original was `20261225T004758Z`. The intermediate control used the new Debian container before the performance edits. The final ISO was `20261225T014803Z-3cdfc3efa2`. These measurements combine multiple changes, including library sourcing and Python bytecode. Run the following without other VM workloads.

~~~sh
for i in 1 2 3; do ACCEL=kvm CPUS=2 BOOT_TIMEOUT=180 python3 tests/desktop/bench.py; done
ACCEL=tcg CPUS=2 BOOT_TIMEOUT=180 python3 tests/desktop/bench.py
~~~

## Costs and remaining work

The archive read count fell about 32%. Cache occupancy increased by 192 MiB. The KVM idle supervisor heap increased from 25,149,440 to 26,247,168 bytes. With the browser open it increased from 26,849,280 to 28,274,688 bytes. These figures exclude process memory and cache slabs. Retaining source and adding precompiled modules increases image size. The browser and saved process state also involve software rendering, third-party code and synchronization. WebEngine video, image and JavaScript regression checks run separately from startup sampling.

The resize probe transferred fewer bytes, yet its KVM presentation rate decreased about 4%. Drag remained roughly flat. The Enter probe is too coarse to attribute small differences. Aim future work at input wakeups, cache reclamation, X server polling and guest-side per-thread accounting. See [graphics](graphics-performance.md), [scheduling](scheduler-performance.md), [storage](storage-performance.md) and [PyPerf](profiling.md).

## WHPX investigation

Windows QEMU 11.1.0 reached the guest prompt with WHPX. With the ordinary in-process reset it stopped progressing after storage synchronization on both a two-CPU graphical boot and a one-CPU text boot, with no new UEFI marker within 23 seconds. Diagnostic output included an interrupt-vector warning. An attempted interrupt-controller option was rejected on this host. The same TCG text run reached three successive boots and powered off. These observations narrow the failure to the accelerated reset path. They do not establish a specific APIC, firmware or hypervisor defect.

The Windows WHPX launcher supplies a dedicated QEMU exit device and a host-only fw_cfg marker. A requested guest reboot signals status 85 after shutdown preparation. Only that status starts a fresh QEMU process with the same variable store, media and launch settings. Ordinary shutdown exits. Panics do not request a restart. TCG still resets in process.

For validation the launcher ran headlessly with serial output redirected to a local test socket and a disposable marked home image. Two WHPX reboot requests produced three two-CPU X desktops. The saved marker survived both, PyBrowser became active, and shutdown returned zero. The workaround does not repair in-process WHPX reset. TCG remains the default. No host virtualization setting changed.

## The remaining launch stall

A second KVM probe booted the published Windows ISO, sampled PyPerf while idle, opened PyFiles and then opened PyBrowser. Demand mode reported 5,811 archive misses and 3,220 ms cumulative media service time. The longest application-dispatch pass reached 1,890 ms and the maximum recorded timer delay was 1,900 ms. A time budget cannot interrupt a synchronous library mapping already in progress.

In one comparison run with `ramboot=full nousb` on the same virtual optical device, the longest pass reached 180 ms. The desktop took 8.39 s from launch because firmware copied the archive first. PyFiles opened in 1.16 s and PyBrowser in 1.57 s. Remaining physical memory at the browser sample was 668,168,192 bytes against 1,010,307,072 bytes in demand mode. This pair suggests where to investigate asynchronous file mapping. It is a separate workload from the timing table and is insufficient to characterize worst-case latency.
