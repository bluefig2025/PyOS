"""Build a read-only application library archive from Debian 13 amd64 packages."""

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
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
    paths = sorted(path for path in owners if path.startswith("/usr/"))
    matches = subprocess.check_output(["dpkg-query", "-S", *paths], text=True)
    installed = {line.split(":", 1)[0] for line in matches.splitlines()}
    installed.add("ca-certificates")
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
    put("/bin/python", out / "python")
    dependencies(out / "python")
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
    for pkg in ("shiboken6", "PySide6"):
        for p in (site / pkg).rglob("*"):
            if p.suffix in (".py", ".so"):
                put("/packages/" + str(p.relative_to(site)), p)
                if p.suffix == ".so":
                    dependencies(p)
    qpa = lib / "qt6/plugins/platforms/libqoffscreen.so"
    put("/plugins/platforms/libqoffscreen.so", qpa)
    dependencies(qpa)
    for p in Path("runtime/apps").glob("*.py"):
        if p.name != "bundle.py":
            put("/packages/" + p.name, p)
    for path in Path("/usr/lib/locale/C.utf8").rglob("*"):
        if path.is_file():
            put(str(path), path)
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
    put("/etc/hosts", b"127.0.0.1 localhost\n")
    put("/etc/resolv.conf", b"nameserver 10.0.2.3\n")
    put("/etc/nsswitch.conf", b"hosts: files dns\n")
    put("/etc/passwd", b"user:x:1000:1000:PyOS:/home/user:/bin/python\n")
    put("/etc/group", b"user:x:1000:\n")
    put("/etc/os-release", b"NAME=PyOS\nVERSION_ID=" + Path("VERSION").read_bytes())
    put("/proc/sys/kernel/osrelease", Path("VERSION").read_bytes())
    put("/sys/devices/system/cpu/online", b"0\n")
    put("/sys/devices/system/cpu/possible", b"0\n")
    put("/sys/devices/system/cpu/present", b"0\n")
    notices()
    # File offsets are relative to the first byte after the index.
    index = {}
    with (out / "blob").open("wb") as blob:
        for name, source in sorted(files.items()):
            data = source if isinstance(source, bytes) else source.read_bytes()
            index[name] = (blob.tell(), len(data))
            blob.write(data)
    directory = json.dumps(index, separators=(",", ":")).encode()
    with (out / "apps.pack").open("wb") as f:
        f.write(
            struct.pack("<QQ", 8 + len(directory) + (out / "blob").stat().st_size, len(directory))
        )
        f.write(directory)
        with (out / "blob").open("rb") as blob:
            import shutil

            shutil.copyfileobj(blob, f)
        print(len(index), "files", f.tell(), "bytes")
    (out / "sources").write_text("\n".join(sorted(owners)) + "\n")


if __name__ == "__main__":
    main()
