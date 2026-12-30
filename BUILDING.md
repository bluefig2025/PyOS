# Build PyOS 26.0

The reference environment is Debian 13 amd64, native, under WSL2 on a Linux filesystem, or in an amd64 container. The desktop and application profiles require Debian's Python 3.13 ABI and matching multiarch libraries. On Ubuntu use the container below. Native Ubuntu builds, other architectures and native Windows compilation are unverified.

## Fresh Debian machine

Run from the directory containing `VERSION`. Install packages once as an administrator. Build as a regular user.

~~~sh
sudo bash scripts/deps.sh
make check-deps
make -j4 release
sha256sum dist/PyOS-26.0-x86_64.iso
~~~

`make deps` runs the same installer when Make and sudo are available. Download access to Debian, Python.org and the Python package file host is needed on first use. The default output is **one hybrid ISO**. Neither a running VM nor an existing system disk is needed. There is no automatic upload, mirror, signing-key export or VM launch.

## Isolated container on a Linux host

Use an amd64 Docker engine with access to the source folder. These commands mount the source read-only and leave outputs owned by your account. The generated container image can be reused. The standalone installation script has no build-context dependencies.

~~~sh
docker build -t pyos-build:trixie -f - scripts <<'EOF'
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
COPY deps.sh /tmp/deps.sh
RUN bash /tmp/deps.sh
EOF
mkdir -p build dist .pyos-cache
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD:/src:ro" -v "$PWD/build:/out" -v "$PWD/dist:/release" \
  -v "$PWD/.pyos-cache:/cache" -w /src -e HOME=/tmp \
  -e BUILD_DIR=/out -e DIST_DIR=/release -e CACHE_DIR=/cache \
  pyos-build:trixie make -j4 release
~~~

Repeat with `--network none -e OFFLINE=1` before the image name to use the populated cache. The package installation layer uses Debian's current signed packages. See [dependency provenance](docs/dependencies.md) for differences from a fixed snapshot.

## Build controls

| Command | Effect |
|---|---|
| `make help`, `make check-deps` | Show entry points and check common programs, ABI and headers |
| `make configure` | Record build directories, profile, mode and jobs |
| `make toolchain`, `make runtime` | Prepare the compiler wrappers, static interpreter and guest libc |
| `make bootloader`, `make kernel` | Build individual native products under the managed work directory |
| `make userspace`, `make applications` | Prepare the selected application bundle and its prerequisites |
| `make release` | Build the selected profile in release mode with optimized native code and reduced logging |
| `make iso`, `make checksum` | Assemble the image or print its digest |
| `make clean` | Remove managed intermediates for all profiles while retaining configuration, cache and ISO |
| `make distclean` | Also remove the managed build configuration. Published images remain in place |
| `make cache-clean` | Drop the selected managed cache, including compiled runtimes. Requires new downloads |
| `make installed` | Explicitly build a disposable, tested installation fixture in `build/test-images` |
| `make test`, `make test-boot`, `make test-hardware` | Run unit, guest and peripheral checks |

`PROFILE=full` is the default. [Profile contents](docs/build-profiles.md) explain what each image starts. Use `BUILD_TYPE=development`, `debug` or `release`. Debug uses `-Og` for the bridge and HAL, release uses `-O2`. `DEBUG_LOGGING=0` limits kernel debug messages. The firmware loader uses conservative compilation. Use `LOW_MEMORY=1` to cap build parallelism at two, or specify `JOBS=4` or `-j4`. Avoid unbounded `-j`.

~~~sh
make -j6 BUILD_DIR="$HOME/pyos work" DIST_DIR="$HOME/pyos output" CACHE_DIR="$HOME/.cache/pyos"
make OFFLINE=1 PROFILE=desktop DIST_DIR=dist-desktop
~~~

Keep `CACHE_DIR` free of whitespace for musl's generated compiler wrapper. Use distinct non-overlapping directories outside source subtrees and VM data. Keep the same variable assignments when cleaning. Never clean a cache while another build uses it. The dependency cache defaults to `~/.cache/pyos/portable-v1`.

## Run

~~~sh
sudo apt-get install qemu-system-x86 ovmf
python3 tools/run.py --iso
ACCEL=kvm CPUS=2 MEMORY=2816M python3 tools/run.py --iso
ACCEL=tcg python3 tools/run.py --usb --offline
PYOS_MENU=1 python3 tools/run.py --usb
PYOS_BOOT_OPTIONS="chromebook ramboot=full" python3 tools/run.py --usb
~~~

Use KVM only with an accessible `/dev/kvm`. Automatic mode falls back to TCG. `--serial` requests the text console. Override firmware paths with `OVMF_CODE` and `OVMF_VARS`, matching the 4 MiB OVMF pair. The launcher creates a private copy of the variable store. Use `make debug` with [the debugging guide](docs/debugging.md). On Windows see the [launcher instructions](README.md#windows).

Plain `make`, `make run` and most guest test targets build in development mode by default and share the ISO filename. To keep a release build while testing, use `make BUILD_TYPE=release test-boot` or run the Python launcher directly. To verify a downloaded checksum file, put it alongside the ISO and run `(cd dist && sha256sum -c PyOS-26.0-x86_64.iso.sha256)`.

## Capacity and recovery

The clean container used roughly 1.36 GB of intermediate files, 0.70 GB of cache and 0.79 GB for the ISO. Budget at least 5 GB free beyond packages for one full build and more for other profiles and tests. Sampled anonymous memory reached 673 MB at ten jobs, excluding filesystem cache, the OS and VM. This is one observation. Allow several GB for the build host plus guest RAM.

For a missing package install the Debian dependencies. For a checksum failure, check network and mirror availability, then retry online. Never skip verification. If an older image appears, check `DIST_DIR`, the VM's attached file and `cat /proc/build`. See [build internals](docs/build-system.md), [reproducibility](docs/reproducible-builds.md) and [tests](docs/testing.md).
