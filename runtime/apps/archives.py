"""Bounded single-file archive creation and flat, exclusive extraction."""

import os, zipfile, tarfile, stat, shutil


def create(path, source):
    name = os.path.basename(source)
    st = os.lstat(source)
    if not stat.S_ISREG(st.st_mode) or st.st_size > 4 << 20:
        raise ValueError("select a regular file up to 4 MiB")
    if path.endswith(".zip"):
        with zipfile.ZipFile(
            path, "x", compression=zipfile.ZIP_DEFLATED, strict_timestamps=False
        ) as ar:
            ar.write(source, name)
    else:
        mode = next(
            (
                v
                for k, v in (
                    (".tar", "x"),
                    (".tar.gz", "x:gz"),
                    (".tar.bz2", "x:bz2"),
                    (".tar.xz", "x:xz"),
                )
                if path.endswith(k)
            ),
            None,
        )
        if not mode:
            raise ValueError("unsupported archive extension")
        with tarfile.open(path, mode) as ar:
            ar.add(source, name, recursive=False)


def members(path, dest=None):
    iszip = zipfile.is_zipfile(path)
    if os.path.getsize(path) > 8 << 20:
        raise ValueError("archive too large")
    with zipfile.ZipFile(path) if iszip else tarfile.open(path) as ar:
        total = 0
        seen = set()
        items = []
        for info in ar.infolist() if iszip else ar:
            if iszip:
                name, size = info.filename, info.file_size
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError("symbolic link")
            else:
                if not info.isfile():
                    raise ValueError("regular files only")
                name, size = info.name, info.size
            if (
                not name
                or name in (".", "..")
                or "/" in name
                or "\\" in name
                or ":" in name
                or name in seen
            ):
                raise ValueError("unsafe or nested archive entry")
            total += size
            if size < 0 or size > 4 << 20 or total > 16 << 20 or len(items) >= 512:
                raise ValueError("extraction limit")
            items.append((info, name, size))
            seen.add(name)
        if dest:
            os.mkdir(dest, 0o700)
        for info, name, size in items:
            if dest:
                with ar.open(info) if iszip else ar.extractfile(info) as src, open(
                    os.path.join(dest, name), "xb"
                ) as out:
                    shutil.copyfileobj(src, out, 65536)
            yield name, size
