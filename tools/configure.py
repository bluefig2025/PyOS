"""Validate dependencies and stage only first-party frozen modules."""
import pathlib
import runpy
import shutil
import subprocess
import argparse
import os

ROOT = pathlib.Path.cwd()
TOOLCHAIN = pathlib.Path(os.environ["PYOS_TOOLCHAIN"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-type", choices=["development", "debug", "release"], default="development")
    parser.add_argument("--debug-logging", choices=["0", "1"], default="1")
    options = parser.parse_args()
    for tool in ("gcc", "make", "ld", "nm", "objcopy", "python3"):
        if not shutil.which(tool):
            raise SystemExit("missing " + tool + "; run make deps")
    if not pathlib.Path("/usr/include/efi/efi.h").exists():
        raise SystemExit("missing gnu-efi; run make deps")
    version = (ROOT / "VERSION").read_text().strip()
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    header = '#define PYOS_VERSION "' + version + '"\n#define PYOS_BUILD_TYPE "' + options.build_type + '"\n#define PYOS_DEBUG_LOGGING ' + options.debug_logging + '\n'
    if not (build / "version.h").exists() or (build / "version.h").read_text() != header:
        (build / "version.h").write_text(header)
    # Reuse the console font without depending on the interpreter during panic.
    font = runpy.run_path(str(ROOT / "drivers/font.py"))["FONT"]
    if len(font) != 128 * 8:
        raise SystemExit("invalid console font")
    glyphs = build / "panic_font.h"
    contents = "static const unsigned char panic_font[] = {" + ",".join(map(str, font)) + "};\n"
    if not glyphs.exists() or glyphs.read_text() != contents:
        glyphs.write_text(contents)
    frozen = build / "frozen"
    frozen.mkdir(exist_ok=True)
    expected = set()
    for source, dest in (("desktop","desktop"), ("gui","gui"), ("pyinput","pyinput"), ("graphics","graphics"), ("applications","applications"), ("kernel", "kernel"), ("drivers", "drivers"), ("userspace", "userspace"), ("libraries/pyos", "pyos")):
        for path in (ROOT / source).rglob("*.py"):
            if source=="userspace" and (path.name=="main.py" or "utilities" in path.parts):continue
            if source == "drivers" and path.name in ("input_worker.py", "protocol.py"):
                continue
            if source == "applications" and path.name not in ("__init__.py", "registry.py"):
                continue
            target = frozen / dest / path.relative_to(ROOT / source)
            expected.add(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.read_bytes() != path.read_bytes():
                target.write_bytes(path.read_bytes())
    wire = ROOT / "libraries/user/wire.py"
    expected.add(frozen / "wire.py")
    shutil.copyfile(wire, frozen / "wire.py")
    expected.add(frozen / "pyos_import.py")
    shutil.copyfile(wire.parent / "pyos_import.py", frozen / "pyos_import.py")
    user = build / "user-frozen"
    user.mkdir(exist_ok=True)
    files = {p.relative_to(ROOT / "libraries/user"): p for p in (ROOT / "libraries/user").rglob("*.py")}
    for folder in ("applications", "gui"):
        for path in (ROOT / folder).glob("*.py"):
            if path.name != "registry.py":
                files[path.relative_to(ROOT)] = path
    for name in ("drivers/__init__.py", "drivers/keyboard.py", "drivers/input_worker.py", "drivers/protocol.py", "pyinput/__init__.py"):
        files[pathlib.Path(name)] = ROOT / name
    for name, path in files.items():
        target = user / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != path.read_bytes():
            target.write_bytes(path.read_bytes())
    for old in user.rglob("*.py"):
        if old.relative_to(user) not in files:
            old.unlink()
    for obsolete in frozen.rglob("*.py"):
        if obsolete not in expected:
            obsolete.unlink()
    print("Configured PyOS", version, "CPython 3.13.5")
    licenses = build / "runtime-licenses"
    licenses.mkdir(exist_ok=True)
    modules = TOOLCHAIN / "Python-3.13.5/Modules"
    notices = [(modules / "expat/COPYING").read_text()]
    for name in ("_hacl/Hacl_Hash_SHA2.c", "_decimal/libmpdec/mpdecimal.c"):
        notices.append(name + "\n" + (modules / name).read_text().split("*/", 1)[0] + "*/\n")
    (licenses / "CPYTHON-COMPONENTS.txt").write_text("\n".join(notices))
    gcc_major = subprocess.check_output(["gcc", "-dumpversion"], text=True).strip().split(".")[0]
    for source, name in ((ROOT / "licenses/DEJAVU.txt", "DEJAVU.txt"), (TOOLCHAIN / "Python-3.13.5/LICENSE", "CPYTHON-LICENSE.txt"),
                         (TOOLCHAIN / "musl-1.2.5/COPYRIGHT", "MUSL-COPYRIGHT.txt"),
                         (pathlib.Path("/usr/share/doc/gnu-efi/copyright"), "GNU-EFI-COPYRIGHT.txt"),
                         (pathlib.Path("/usr/share/doc/gcc-" + gcc_major + "-base/copyright"), "GCC-RUNTIME-COPYRIGHT.txt"),
                         (ROOT / "LICENSE", "PYOS-LICENSE.txt"),
                         (ROOT / "licenses/FONT8X8-NOTICE.txt", "FONT8X8-NOTICE.txt")):
        if not source.exists():
            raise SystemExit("Required license notice missing: " + str(source))
        shutil.copyfile(source, licenses / name)


if __name__ == "__main__":
    main()
