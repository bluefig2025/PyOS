"""Produce the CPython frozen table using the matching build interpreter."""
import marshal
import os
from pathlib import Path

out = Path("build/cp")
lib = Path(os.environ["PYOS_TOOLCHAIN"]) / "Python-3.13.5/Lib"
# Skip test data, developer tools and GUIs requiring an external platform.
exclude = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip",
           "venv", "lib2to3", "turtle.py", "__pycache__", "__phello__"}
def table(role, source):
    entries = {}
    for root in (lib, source):
        for path in sorted(root.rglob("*.py")):
            parts = path.relative_to(root).parts
            if set(parts) & exclude:
                continue
            pkg = path.name == "__init__.py"
            name = ".".join(parts[:-1] + (() if pkg else (path.stem,)))
            if not name or name in ("importlib._bootstrap", "importlib._bootstrap_external"):
                continue
            filename = ("lib/python3.13/" if root == lib else "") + "/".join(parts)
            entries[name] = (marshal.dumps(compile(path.read_bytes(), filename, "exec")), int(pkg))
    prefix = out / role
    with prefix.with_suffix(".bin").open("wb") as data, prefix.with_suffix(".c").open("w") as c:
        c.write('#include <Python.h>\nextern const unsigned char modules[];\n')
        c.write('const struct _frozen frozen[] = {\n')
        for name, (code, pkg) in entries.items():
            c.write('{"%s",modules+%d,%d,%d},\n' % (name, data.tell(),len(code),pkg))
            data.write(code)
        c.write('{0}};\n')
        print(role, len(entries), "frozen modules,", data.tell(), "bytes")
    prefix.with_suffix(".S").write_text('.section .rodata\n.global modules\nmodules:\n.incbin "%s.bin"\n' % prefix)
out.mkdir(exist_ok=True)
table("system", Path("build/frozen"))
table("program", Path("build/user-frozen"))
