"""Portable source-only build. All writes belong to the chosen build, cache and output directories."""

import contextlib, fcntl, hashlib, json, os, platform, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from dependencies import digest, obtain, prepare, levels

ROOT = Path(__file__).resolve().parents[1]
TREES = "applications boot desktop drivers graphics gui hal kernel libraries licenses pyinput runtime scripts tools userspace".split()
FILES = "VERSION LICENSE THIRD_PARTY_NOTICES.md dependencies.lock debian13.lock Makefile docs/screenshots/desktop-clean.png".split()
VERSION = (ROOT / "VERSION").read_text().strip()
NAME = "PyOS-" + VERSION + "-x86_64.iso"
ENV = os.environ
PROFILE = ENV.get("PROFILE") or "full"
MODE = ENV.get("BUILD_TYPE") or "development"
BUILD = Path(ENV.get("BUILD_DIR") or "build").resolve()
DIST = Path(ENV.get("DIST_DIR") or "dist").resolve()
CACHE = Path(ENV.get("CACHE_DIR") or Path.home() / ".cache/pyos").resolve() / "portable-v1"
OUT = BUILD / "pyos-v1"
JOBS = int(ENV.get("JOBS") or min(8, os.cpu_count() or 1))
if ENV.get("LOW_MEMORY") == "1":
    JOBS = min(JOBS, 2)


def sources(root):
    for name in TREES:
        for f in sorted((root / name).rglob("*")):
            if name == "tools" and f.name not in (
                "build.py",
                "dependencies.py",
                "configure.py",
                "image.py",
                "panic_symbols.py",
                "repository.py",
            ):
                continue
            if name == "scripts" and f.name != "bootloader.sh":
                continue
            if f.is_file() and "__pycache__" not in f.parts and f.suffix not in (".pyc", ".pyo"):
                yield f
    for name in FILES:
        yield root / name


def key(*items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def run(*cmd):
    print("+", *cmd, flush=True)
    subprocess.run(cmd, check=True)


@contextlib.contextmanager
def locked(path):
    path.mkdir(parents=True, exist_ok=True)
    with (path / ".lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def managed(path, create=True):
    if path.is_symlink() or path == ROOT or path.is_relative_to(ROOT / "data"):
        raise SystemExit(f"Unsafe generated directory: {path}")
    marker = path / ".pyos-generated"
    if path.exists():
        if not marker.is_file() or marker.read_text() != "PyOS-v1":
            raise SystemExit(f"Refusing unmanaged directory: {path}")
    elif create:
        path.mkdir(parents=True)
        marker.write_text("PyOS-v1")


def stage(label, signature, destination, action):
    marker = Path("build") / (label + ".key")
    if destination.exists() and marker.is_file() and marker.read_text() == signature:
        return
    marker.unlink(missing_ok=True)
    t = time.monotonic()
    action()
    if not destination.exists():
        raise SystemExit("Missing output: " + str(destination))
    marker.write_text(signature)
    print(f"{label}: {time.monotonic() - t:.2f}s", flush=True)


def check():
    os_id = platform.freedesktop_os_release()
    print(
        os_id["PRETTY_NAME"],
        platform.machine(),
        "WSL" if "microsoft" in platform.release().lower() else "native/container",
    )
    tools = "gcc make ld nm ar objcopy python3 curl tar xz xorriso mcopy mmd mkfs.fat"
    if PROFILE != "minimal":
        tools += " dpkg-deb dpkg-query openssl ldd"
        if sys.version_info[:2] != (3, 13):
            raise SystemExit(
                "Application profiles require Debian 13 with CPython 3.13. See BUILDING.md."
            )
    missing = [t for t in tools.split() if not shutil.which(t)]
    if not Path("/usr/include/efi/efi.h").exists():
        missing.append("gnu-efi")
    if missing:
        raise SystemExit("Install build dependencies with make deps. Missing " + ", ".join(missing))
    if platform.machine() != "x86_64":
        raise SystemExit("An x86-64 build host is required")


def main(target):
    if (
        PROFILE not in levels
        or MODE not in ("development", "debug", "release")
        or not 1 <= JOBS <= 256
    ):
        raise SystemExit("Check PROFILE, BUILD_TYPE and JOBS. See make help.")
    if any(d.is_relative_to(ROOT / "data") for d in (BUILD, DIST, CACHE)):
        raise SystemExit("Build outputs cannot use persistent guest storage")
    if target == "cache-clean":
        managed(CACHE, False)
        if CACHE.exists():
            shutil.rmtree(CACHE)
        return
    if target in ("clean", "distclean"):
        managed(OUT, False)
        if OUT.exists():
            for folder in OUT.iterdir():
                if folder.name in (".pyos-generated", ".lock", "config.json"):
                    continue
                if folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder)
                else:
                    folder.unlink()
            if target == "distclean":
                shutil.rmtree(OUT)
        return
    check()
    if target == "check-deps":
        return
    if BUILD == DIST or DIST.is_relative_to(OUT) or DIST.is_relative_to(CACHE):
        raise SystemExit("Set distinct build and distribution directories")
    if any(ch.isspace() for ch in str(CACHE)):
        raise SystemExit("musl requires a CACHE_DIR without whitespace")
    managed(OUT)
    ENV.update(
        JOBS=str(JOBS),
        PROFILE=PROFILE,
        APPS=str(int(PROFILE != "minimal")),
        BUILD_TYPE=MODE,
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
        TZ="UTC",
        LC_ALL="C.UTF-8",
    )
    ENV.pop("MAKEFLAGS", None)
    if not ENV.get("SOURCE_DATE_EPOCH"):
        ENV.pop("SOURCE_DATE_EPOCH", None)
    ENV["ac_cv_prog_HAS_GIT"] = "notfound"
    with locked(OUT):
        cfg = dict(profile=PROFILE, mode=MODE, jobs=JOBS, cache=str(CACHE), dist=str(DIST))
        (OUT / "config.json").write_text(json.dumps(cfg, indent=2))
        if target == "configure":
            return
        managed(CACHE)
        work = OUT / (PROFILE + "-" + MODE)
        work.mkdir(exist_ok=True)
        for n in TREES + [
            "VERSION",
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
            "docs",
            "dependencies.lock",
            "debian13.lock",
        ]:
            link = work / n
            if link.is_symlink() and link.resolve() != ROOT / n:
                link.unlink()
            if not link.is_symlink():
                link.symlink_to(ROOT / n)
        os.chdir(work)
        b = Path("build")
        b.mkdir(exist_ok=True)
        inputs = {str(f.relative_to(ROOT)): digest(f) for f in sources(ROOT)}

        def subset(*names):
            return {k: v for k, v in inputs.items() if k.startswith(names)}

        source = key(inputs, MODE, PROFILE)
        lock = json.loads((ROOT / "dependencies.lock").read_text())
        packages = subprocess.check_output(["dpkg-query", "-W"], text=True)
        (b / "host-packages.txt").write_text(packages)
        host = key(
            packages,
            subprocess.check_output(["gcc", "-dumpfullversion"], text=True),
            platform.machine(),
        )
        tc = key(
            host,
            subset(
                "runtime/cpython/build.sh", "runtime/cpython/libc.sh", "runtime/apps/freethread.sh"
            ),
            {n: s for n, s in lock.items() if s["method"] == "source"},
            str(CACHE),
        )
        tcdir = CACHE / tc[:20]
        ENV["PYOS_TOOLCHAIN"] = str(tcdir)
        debug = ENV.get("DEBUG_LOGGING") or ("0" if MODE == "release" else "1")
        common = subset("tools/build.py", "tools/dependencies.py", "Makefile", "VERSION")
        loader = key(common, host, subset("boot/", "hal/include/boot.h", "scripts/bootloader"))

        def bootloader():
            stage(
                "bootloader",
                loader,
                b / "BOOTX64.EFI",
                lambda: run("bash", "-e", "scripts/bootloader.sh"),
            )

        if target == "bootloader":
            bootloader()
            return
        with locked(CACHE):
            files = obtain(lock, CACHE / "archives", PROFILE, JOBS)
            tcdir.mkdir(exist_ok=True)
            for n, f in files.items():
                if lock[n]["method"] == "source":
                    if not (tcdir / n).is_file() or digest(tcdir / n) != lock[n]["sha256"]:
                        shutil.copyfile(f, tcdir / n)
            if not (tcdir / "built").exists():
                run("bash", "runtime/cpython/build.sh")
                run("bash", "runtime/cpython/libc.sh")
                (tcdir / "built").touch()
            if target in ("runtime", "toolchain"):
                return
            if PROFILE != "minimal" and target != "kernel":
                run("bash", "runtime/apps/freethread.sh")
        print(f"PyOS {VERSION} {PROFILE} {source[:16]} ({JOBS} jobs)", flush=True)
        kernel = key(
            tc,
            common,
            MODE,
            debug,
            subset(
                "kernel/",
                "desktop/",
                "applications/",
                "graphics/",
                "gui/",
                "pyinput/",
                "drivers/",
                "libraries/",
                "hal/",
                "runtime/cpython/",
                "runtime/net/",
                "tools/configure",
                "tools/panic",
                "userspace/pyinit/__init__",
                "userspace/pyshell",
                "userspace/pycoreutils",
                "userspace/admin.py",
                "userspace/__init__.py",
                "licenses/",
                "LICENSE",
            ),
        )

        def compile_kernel():
            run("python3", "tools/configure.py", "--build-type", MODE, "--debug-logging", debug)
            run("bash", "runtime/cpython/link.sh")
            run("objcopy", "--strip-debug", b / "cp/kernel.elf", b / "kernel.elf")

        if not (b / "runtime-licenses/CPYTHON-LICENSE.txt").exists():
            (b / "kernel.key").unlink(missing_ok=True)
        stage("kernel", kernel, b / "kernel.elf", compile_kernel)
        if target == "kernel":
            return
        bootloader()
        epoch = ENV.get("SOURCE_DATE_EPOCH")
        identity = key(source, epoch, ENV.get("BUILD_ID"), host, debug)
        info = b / "os-release"

        def identify():
            stamp = time.strftime(
                "%Y%m%dT%H%M%SZ", time.gmtime(int(epoch) if epoch else time.time())
            )
            ident = ENV.get("BUILD_ID") or stamp + "-" + identity[:10]
            if not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", ident):
                raise SystemExit("Invalid BUILD_ID")
            info.write_text(
                f'NAME=PyOS\nVERSION_ID={VERSION}\nID=pyos\nPRETTY_NAME="PyOS {VERSION}"\nBUILD_ID={ident}\nPYOS_PROFILE={PROFILE}\n'
            )

        stage("identity", identity, info, identify)
        if PROFILE != "minimal":
            stage(
                "packages",
                key(lock, host, PROFILE, str(CACHE), subset("tools/dependencies.py")),
                b / "apps/staging",
                lambda: prepare(lock, files, b / "apps"),
            )
            if not (b / "apps/index").is_file() or not (b / "runtime-licenses/APPS.txt").is_file():
                (b / "applications.key").unlink(missing_ok=True)
            stage(
                "applications",
                identity,
                b / "apps/blob",
                lambda: run("python3", "runtime/apps/bundle.py"),
            )
        if target in ("applications", "userspace"):
            return
        DIST.mkdir(parents=True, exist_ok=True)
        iso = DIST / NAME

        def package():
            run("python3", "tools/image.py", str(iso))
            (b / "iso.stat").write_text(str(iso.stat().st_mtime_ns))

        if not (b / "iso.stat").exists() or (
            iso.exists() and str(iso.stat().st_mtime_ns) != (b / "iso.stat").read_text()
        ):
            (b / "iso.key").unlink(missing_ok=True)
        stage("iso", key(identity, kernel, loader, str(iso)), iso, package)
        print(iso, iso.stat().st_size, "bytes", info.read_text().splitlines()[4])
        if target == "checksum":
            print(digest(iso) + "  " + iso.name)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit("PyOS build failed: " + str(exc))
