"""Load guest source after builtin and frozen modules."""
from importlib.util import spec_from_loader
import sys


class Source:
    def __init__(self, filename, code):
        self.filename = filename
        self.code = code

    def create_module(self, spec):
        return None

    def get_code(self, fullname):
        return compile(self.code, self.filename, "exec")

    def exec_module(self, module):
        module.__file__ = self.filename
        exec(self.get_code(module.__name__), module.__dict__)


class Finder:
    def find_spec(self, fullname, path=None, target=None):
        leaf = fullname.rsplit(".", 1)[-1]
        if not leaf.isidentifier():
            return None
        for folder in sys.path if path is None else path:
            if not isinstance(folder, str):
                continue
            stem = folder.rstrip("/") + "/" + leaf
            for package in (True, False):
                filename = stem + ("/__init__.py" if package else ".py")
                try:
                    with open(filename, "r") as f:
                        code = f.read()
                except (ValueError, OSError):
                    continue
                spec = spec_from_loader(fullname, Source(filename, code),
                                        origin=filename, is_package=package)
                if package:
                    spec.submodule_search_locations = [stem]
                return spec


def install(script=None):
    if script and "/" in script:
        sys.path.append(script.rsplit("/", 1)[0] or "/")
    elif script:
        import os
        sys.path.append(os.getcwd())
    for path in ("/home/user", "/usr/lib"):
        if path not in sys.path:
            sys.path.append(path)
    sys.meta_path.append(Finder())
