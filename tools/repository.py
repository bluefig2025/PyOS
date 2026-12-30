"""Build a signed, image-local development repository. No key is distributed."""

import json, hashlib, subprocess, tempfile, base64, sys
from pathlib import Path


def encode(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":")).encode()


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, source, commands, desc, deps in (
        ("pynano", "pynano", ["nano", "pynano"], "Python terminal text editor", []),
        ("pyhtop", "pyutils", ["pyhtop"], "Process table", []),
        ("pygrep", "pyutils", ["pygrep"], "Search text using Python regular expressions", []),
        ("pyfindutils", "pyutils", ["pyfind"], "Walk a directory tree", []),
        (
            "pycoreutils",
            "pyutils",
            ["pycat", "pywc", "pyhead", "pytail"],
            "Python stream utilities",
            ["pygrep"],
        ),
        ("pywget", "pyutils", ["pywget"], "Download to a new file", []),
    ):
        data = Path("userspace/utilities", source + ".py").read_bytes()
        target = folder / (name + ".pypkg")
        meta = dict(
            name=name,
            version="26.0",
            description=desc,
            depends=deps,
            commands=commands,
            format=1,
            abi="26.0",
            architecture="x86_64",
            license="MIT",
            size=len(data),
        )
        target.write_bytes(encode(dict(meta=meta, script=base64.b64encode(data).decode())))
        index[name] = dict(meta, sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    manifest = folder / "index.json"
    manifest.write_bytes(encode(index))
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "dev.key"

        def run(*args):
            subprocess.run(["openssl", *args], check=True)

        run("genpkey", "-algorithm", "ED25519", "-out", key)
        run("pkey", "-in", key, "-pubout", "-outform", "DER", "-out", folder / "key.der")
        run(
            "pkeyutl",
            "-sign",
            "-inkey",
            key,
            "-rawin",
            "-in",
            manifest,
            "-out",
            folder / "index.sig",
        )


if __name__ == "__main__":
    build(Path("build/repository"))
