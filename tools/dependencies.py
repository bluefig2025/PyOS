"""Content-verified downloads shared by profiles. No network in offline mode."""

import hashlib, json, os, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

levels = ("minimal", "core", "desktop", "full")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def obtain(lock, cache, profile, jobs):
    cache.mkdir(parents=True, exist_ok=True)

    def fetch(item):
        name, spec = item
        if levels.index(spec["profile"]) > levels.index(profile):
            return
        src = cache / (spec["sha256"] + "-" + spec["url"].split("/")[-1])
        if not src.exists() or digest(src) != spec["sha256"]:
            if os.getenv("OFFLINE") == "1":
                raise SystemExit("Offline cache missing or corrupt: " + name)
            with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
                partial = Path(temp.name)
            try:
                subprocess.run(
                    [
                        "curl",
                        "-fLsS",
                        "--proto",
                        "=https",
                        "--retry",
                        "3",
                        "--connect-timeout",
                        "20",
                        "-o",
                        partial,
                        spec["url"],
                    ],
                    check=True,
                )
                if digest(partial) != spec["sha256"]:
                    raise SystemExit("Checksum mismatch: " + name)
                print("Verified", name, partial.stat().st_size, flush=True)
                partial.replace(src)
            finally:
                partial.unlink(missing_ok=True)
        return name, src

    with ThreadPoolExecutor(min(5, jobs)) as pool:
        return dict(pair for pair in pool.map(fetch, lock.items()) if pair)


def prepare(lock, files, out):
    import shutil

    if out.exists():
        shutil.rmtree(out)
    (out / "debs").mkdir(parents=True)
    stage = out / "staging"
    for name, path in files.items():
        method = lock[name]["method"]
        if method == "source":
            continue
        target = out / "debs" / lock[name]["url"].split("/")[-1]
        target.symlink_to(path)
        if method == "extract":
            subprocess.run(["dpkg-deb", "-x", target, stage], check=True)
