"""Build a read-only application library archive from Debian 13 amd64 packages."""

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import shutil
import zipfile

out = Path("build/apps").resolve()
stage = out / "staging"
lib = stage / "usr/lib/x86_64-linux-gnu"
site = stage / "usr/lib/python3/dist-packages"
files = {}
owners = set()


def put(name, path):
    files[name] = path
    if isinstance(path, Path) and not path.is_relative_to(out):
        owners.add(str(path.resolve()))


def dependencies(path):
    env = dict(os.environ, LD_LIBRARY_PATH=str(lib))
    for line in subprocess.check_output(["ldd", path], text=True, env=env).splitlines():
        if "not found" in line:
            raise RuntimeError(line)
        if " => /" in line:
            name, src = line.strip().split(" => ")
            put("/lib/" + name, Path(src.split(" (")[0]))


def notices():
    # Record the exact Debian binary versions alongside their copyright texts.
    paths = sorted(
        path
        for path in owners
        if path.startswith("/usr/")
        and not path.startswith(("/usr/share/fonts/X11/", "/usr/share/X11/"))
    )
    matches = subprocess.check_output(["dpkg-query", "-S", *paths], text=True)
    installed = {line.split(":", 1)[0] for line in matches.splitlines()}
    installed.update(("ca-certificates", "xkb-data", "xfonts-base", "libx11-data", "x11-common"))
    texts = []
    seen = set()

    def add(name, raw):
        texts.append("\n==== " + name + " ====\n")
        if raw in seen:
            texts.append("Identical notice included above.\n")
        else:
            texts.append(raw.decode("utf8", "replace") + "\n")
            seen.add(raw)

    for name in sorted(installed):
        version = subprocess.check_output(["dpkg-query", "-W", name], text=True).strip()
        add(version, (Path("/usr/share/doc") / name / "copyright").read_bytes())
    for deb in sorted((out / "debs").glob("*.deb")):
        name = deb.name.split("_", 1)[0]
        add(deb.name, (stage / "usr/share/doc" / name / "copyright").read_bytes())
    for path in sorted(Path("/usr/share/common-licenses").iterdir()):
        if not path.is_symlink():
            add(path.name, path.read_bytes())
    for wheel in sorted((out / "debs").glob("*.whl")) + [
        next((stage / "usr/share/python-wheels").glob("pip-*.whl"))
    ]:
        with zipfile.ZipFile(wheel) as z:
            for entry in z.namelist():
                if Path(entry).name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                    add(wheel.name + "/" + entry, z.read(entry))
    (Path("build/runtime-licenses") / "APPS.txt").write_text("".join(texts))


def main():
    graphics = os.environ["PROFILE"] != "core"
    browser = os.environ["PROFILE"] == "full"
    if sys.version_info[:2] != (3, 13):
        sys.exit("Build the app image with Debian 13 Python 3.13")
    out.mkdir(exist_ok=True, parents=True)
    subprocess.run(
        [
            "gcc",
            "-fPIE",
            "-pie",
            "runtime/apps/main.c",
            "-o",
            out / "python",
            "-l:libpython3.13.so.1.0",
        ],
        check=True,
    )
    free = Path(os.environ["PYOS_TOOLCHAIN"]) / "free313/Python-3.13.5"
    put("/bin/python3t", free / "python")
    put("/lib/libpython3.13t.so.1.0", free / "libpython3.13t.so.1.0")
    dependencies(free / "libpython3.13t.so.1.0")
    for path in (free / "Lib").rglob("*.py"):
        if not set(path.parts) & {"test", "tests", "idlelib", "tkinter", "ensurepip", "turtledemo"}:
            put("/usr/lib/python3.13t/" + str(path.relative_to(free / "Lib")), path)
    extensions = free / (free / "pybuilddir.txt").read_text().strip()
    for path in extensions.iterdir():
        if path.suffix == ".so":
            put("/usr/lib/python3.13t/lib-dynload/" + path.name, path)
            dependencies(path)
        elif path.name.startswith("_sysconfigdata") and path.suffix == ".py":
            put("/usr/lib/python3.13t/" + path.name, path)
    put("/bin/python", out / "python")
    dependencies(out / "python")
    if graphics:
        subprocess.run(
            ["gcc", "-fPIE", "-pie", "runtime/apps/xclient.c", "-o", out / "xclient", "-lX11"],
            check=True,
        )
        put("/bin/xclient", out / "xclient")
        dependencies(out / "xclient")
        subprocess.run(
            [
                "gcc",
                "-Wall",
                "-O2",
                "-fPIE",
                "-pie",
                "runtime/apps/xsession.c",
                "-o",
                out / "xsession",
                "-lX11",
                "-lXfixes",
                "-lXrandr",
                "-l:libXtst.so.6",
                "-l:libXdamage.so.1",
                "-l:libXext.so.6",
            ],
            check=True,
        )
        put("/bin/xsession", out / "xsession")
    subprocess.run(
        ["gcc", "-Wall", "-O2", "-fPIE", "-pie", "runtime/apps/commands.c", "-o", out / "commands"],
        check=True,
    )
    for name in "version startx qt x11 pip pybrowser pyterminal pyedit pyfiles pysettings pytop pydisk pycalculator about".split():
        if (graphics or name in ("version", "pip")) and (browser or name != "pybrowser"):
            put("/bin/" + name, out / "commands")
    if graphics:
        dependencies(out / "xsession")
        subprocess.run(
            [
                "gcc",
                "-Wall",
                "-O2",
                "-fPIE",
                "-pie",
                "runtime/apps/xsetroot.c",
                "-o",
                out / "xsetroot",
                "-lX11",
                "-l:libXmu.so.6",
            ],
            check=True,
        )
        put("/bin/xsetroot", out / "xsetroot")
        dependencies(out / "xsetroot")
        put("/bin/xsetroot.real", Path("/usr/bin/xsetroot"))
        dependencies(Path("/usr/bin/xsetroot"))
    for name in ("libpthread.so.0", "librt.so.1", "libdl.so.2") + (
        ("libX11.so.6",) if graphics else ()
    ):
        path = Path("/usr/lib/x86_64-linux-gnu") / name
        put("/lib/" + name, path)
        dependencies(path)
    for name in ("sh", "cat", "echo", "ls", "true", "false", "printf", "pwd", "uname", "sleep"):
        if not graphics and name in (
            "Xvfb",
            "xkbcomp",
            "xdpyinfo",
            "xwininfo",
            "xclock",
            "xeyes",
            "xcalc",
            "xprop",
            "xrandr",
        ):
            continue
        path = Path("/usr/bin") / name
        put("/bin/" + name, path)
        dependencies(path)
    for name in (
        "Xvfb",
        "xkbcomp",
        "xdpyinfo",
        "xwininfo",
        "xclock",
        "xeyes",
        "xcalc",
        "xprop",
        "xrandr",
        "id",
        "flock",
        "whoami",
        "stty",
        "tty",
        "groups",
        "chmod",
        "chown",
        "chgrp",
        "ln",
        "readlink",
        "stat",
        "dirname",
        "basename",
        "find",
        "sed",
        "awk",
        "realpath",
        "du",
        "timeout",
        "yes",
        "rmdir",
        "test",
        "expr",
        "tee",
        "uniq",
        "diff",
        "cmp",
        "xargs",
        "paste",
        "od",
        "kill",
        "unlink",
        "mktemp",
        "truncate",
        "env",
        "head",
        "tail",
        "sort",
        "wc",
        "grep",
        "tr",
        "mkdir",
        "touch",
        "rm",
        "cp",
        "mv",
        "date",
        "seq",
        "cut",
    ):
        if not graphics and name in (
            "Xvfb",
            "xkbcomp",
            "xdpyinfo",
            "xwininfo",
            "xclock",
            "xeyes",
            "xcalc",
            "xprop",
            "xrandr",
        ):
            continue
        path = Path("/usr/bin") / name
        put("/bin/" + name, path)
        dependencies(path)
    if graphics:
        for folder in (
            "/usr/share/X11/locale",
            "/usr/share/X11/xkb",
            "/usr/share/fonts/X11/misc",
            "/etc/X11/app-defaults",
        ):
            for path in Path(folder).rglob("*"):
                if path.is_file():
                    put(str(path), path)
        for name in ("XErrorDB", "rgb.txt"):
            put("/usr/share/X11/" + name, Path("/usr/share/X11") / name)
        for name in ("glxinfo", "glxgears"):
            if not graphics and name in (
                "Xvfb",
                "xkbcomp",
                "xdpyinfo",
                "xwininfo",
                "xclock",
                "xeyes",
                "xcalc",
                "xprop",
                "xrandr",
            ):
                continue
            path = Path("/usr/bin") / name
            put("/bin/" + name, path)
            dependencies(path)
        mesa = Path("/usr/lib/x86_64-linux-gnu")
        for name in ("libGLX_mesa.so.0", "dri/swrast_dri.so"):
            put("/lib/" + name, mesa / name)
            dependencies(mesa / name)
    put("/bin/python3", out / "python")
    put("/usr/bin/python3", out / "python")
    put("/lib64/ld-linux-x86-64.so.2", Path("/lib64/ld-linux-x86-64.so.2"))
    std = Path("/usr/lib/python3.13")
    for path in sorted(std.rglob("*")):
        if (
            path.name == "sitecustomize.py"
            or not path.is_file()
            or path.suffix not in (".py", ".so")
            or set(path.parts) & {"test", "tests", "idlelib", "tkinter", "ensurepip"}
        ):
            continue
        put(str(path), path)
        if path.suffix == ".so":
            dependencies(path)
    if graphics:
        for pkg in ("shiboken6", "PySide6"):
            for p in (site / pkg).rglob("*"):
                if p.suffix in (".py", ".so"):
                    put("/packages/" + str(p.relative_to(site)), p)
                    if p.suffix == ".so":
                        dependencies(p)
        qpa = lib / "qt6/plugins/platforms/libqoffscreen.so"
        put("/plugins/platforms/libqoffscreen.so", qpa)
        dependencies(qpa)
        xcb = lib / "qt6/plugins/platforms/libqxcb.so"
        put("/plugins/platforms/libqxcb.so", xcb)
        dependencies(xcb)
    if browser:
        # Qt WebEngine loads these components dynamically, outside ldd's graph.
        helper = stage / "usr/lib/qt6/libexec/QtWebEngineProcess"
        put("/bin/QtWebEngineProcess", helper)
        dependencies(helper)
        for path in (stage / "usr/share/qt6/resources").glob("*"):
            if path.is_file():
                put("/" + str(path.relative_to(stage)), path)
        locale = stage / "usr/share/qt6/translations/qtwebengine_locales/en-US.pak"
        put("/" + str(locale.relative_to(stage)), locale)
        tls = lib / "qt6/plugins/tls/libqopensslbackend.so"
        put("/plugins/tls/libqopensslbackend.so", tls)
        dependencies(tls)
        for name in (
            "libudev.so.1",
            "libnssckbi.so",
            "libfreeblpriv3.so",
            "libsoftokn3.so",
            "libnssdbm3.so",
        ):
            path = Path("/usr/lib/x86_64-linux-gnu", name)
            put("/lib/" + name, path)
            dependencies(path)
    import runpy

    if graphics:
        for key in runpy.run_path("desktop/tools.py")["TOOLS"]:
            put("/bin/" + key, out / "commands")
        put("/usr/share/pyos/desktop.png", Path("docs/screenshots/desktop-clean.png").read_bytes())
    subprocess.run([sys.executable, "tools/repository.py"], check=True)
    for path in sorted(Path("build/repository").glob("*")):
        if path.suffix in (".der", ".pypkg", ".json", ".sig"):
            put("/usr/share/pypkg/" + path.name, path.read_bytes())
    for zone in (
        "UTC",
        "America/New_York",
        "America/Chicago",
        "America/Los_Angeles",
        "Europe/London",
        "Europe/Berlin",
        "Asia/Tokyo",
        "Australia/Sydney",
    ):
        put("/usr/share/zoneinfo/" + zone, Path("/usr/share/zoneinfo", zone))
    for name in ("pyhardware", "pyperf"):
        put("/bin/" + name, Path("runtime/apps/diagnostics.py").read_bytes())
    put("/bin/pypkg", Path("runtime/apps/pypkg.py").read_bytes())
    for name in "ps lsblk mount df pynetworkctl pyloginctl pydevctl pyresolvectl pytimedatectl loginctl timedatectl resolvectl networkctl pycurl".split():
        put("/bin/" + name, Path("userspace/utilities/pyutils.py").read_bytes())
    put("/usr/lib/pyos/pyinit/main.py", Path("userspace/pyinit/main.py").read_bytes())
    for p in Path("userspace/pyinit/system").glob("*"):
        put("/usr/lib/pyinit/system/" + p.name, p.read_bytes())
    for name in ("pyctl", "systemctl", "pyjournal", "journalctl", "reboot", "poweroff", "shutdown"):
        put("/bin/" + name, Path("runtime/apps/manage.py").read_bytes())
    if browser:
        put("/usr/share/pyos/pybrowser.png", Path("runtime/apps/pybrowser.png").read_bytes())
    put("/packages/arithmetic.py", Path("applications/calculator.py"))
    for p in Path("runtime/apps").glob("*.py"):
        if not browser and p.name in (
            "pybrowser.py",
            "browser_reader.py",
            "browser_navigation.py",
            "webview.py",
        ):
            continue
        if p.name != "bundle.py":
            put("/packages/" + p.name, p)
    for path in Path("/usr/lib/locale/C.utf8").rglob("*"):
        if path.is_file():
            put(str(path), path)
    for native in (out / "debs").glob("*-cp313-cp313*-*.whl"):
        put("/wheels/" + native.name, native)
    for path in (out / "debs").glob("packaging-25.0-py3-none-any.whl"):
        put("/wheels/" + path.name, path)
    pip = next((stage / "usr/share/python-wheels").glob("pip-*.whl"))
    put("/wheels/" + pip.name, pip)
    with zipfile.ZipFile(pip) as z:
        for name in z.namelist():
            if not name.endswith("/"):
                put("/packages/" + name, z.read(name))
    put(
        "/etc/ssl/certs/ca-certificates.crt",
        b"\n".join(
            p.read_bytes() for p in sorted(Path("/usr/share/ca-certificates/mozilla").glob("*.crt"))
        ),
    )
    for variant in ("", "-Bold"):
        name = "DejaVuSans" + variant + ".ttf"
        put("/fonts/" + name, Path("/usr/share/fonts/truetype/dejavu/" + name))
    put(
        "/etc/fonts/fonts.conf",
        b"<fontconfig><dir>/fonts</dir><cachedir>/tmp/fontcache</cachedir></fontconfig>",
    )
    put("/etc/hosts", b"127.0.0.1 localhost pyos\n")
    put("/etc/resolv.conf", b"nameserver 10.0.2.3\n")
    put("/etc/nsswitch.conf", b"hosts: files dns\n")
    release = Path("build/os-release").read_bytes()
    put("/etc/os-release", release)
    (out / "os-release").write_bytes(release)
    # Include only shipped guest sources, never build caches or host configuration.
    for tree in ("kernel", "drivers", "userspace", "desktop", "applications", "gui", "pyinput"):
        for path in sorted(Path(tree).rglob("*.py")):
            if not path.is_symlink() and "__pycache__" not in path.parts:
                put("/usr/src/pyos/" + path.as_posix(), path.read_bytes())
    for name in ("suite.py", "xapp.py"):
        put("/usr/src/pyos/runtime/apps/" + name, (Path("runtime/apps") / name).read_bytes())
    # Compile frequently imported immutable Python files with the host's
    # matching CPython ABI. Keep sources for tracebacks and inspection.
    from importlib import util, _bootstrap_external as bootstrap

    for name, source in sorted(list(files.items())):
        if name.endswith(".py") and name.startswith(("/usr/lib/python3.13/", "/packages/")):
            if name.startswith("/packages/pip/"):
                continue
            raw = source if isinstance(source, bytes) else source.read_bytes()
            code = compile(raw, name, "exec", dont_inherit=True, optimize=0)
            put(
                util.cache_from_source(name),
                bytes(bootstrap._code_to_hash_pyc(code, util.source_hash(raw), checked=False)),
            )
    notices()
    # File offsets are relative to the first byte after the index.
    index = {}
    with (out / "blob").open("wb") as blob:
        for name, source in sorted(files.items()):
            start = blob.tell()
            if isinstance(source, bytes):
                blob.write(source)
            else:
                with source.open("rb") as stream:
                    shutil.copyfileobj(stream, blob, 1024 * 1024)
            index[name] = (start, blob.tell() - start)
    directory = json.dumps(index, separators=(",", ":")).encode()
    if len(directory) >= 1048576:
        raise ValueError("Application index exceeds firmware limit")
    (out / "index").write_bytes(struct.pack("<QQ", 8 + len(directory), len(directory)) + directory)
    print(len(index), "files", (out / "blob").stat().st_size, "bytes")
    (out / "sources").write_text("\n".join(sorted(owners)) + "\n")


if __name__ == "__main__":
    main()
