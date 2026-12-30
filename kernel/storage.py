from kernel.partitions import parse
from kernel.fat import FAT


def trusted(vol):
    return (
        vol.label == b"PYOSDATA"
        and vol.node("/PYOS.CFG").size <= 128
        and vol.read("/PYOS.CFG") == "PYOS-DATA-1\nmount=/home\n"
        and vol.node("/user").directory
    )


def discover(c):
    f, r = c.fs, c.hw
    f.disks = r.disks
    for d in list(r.disks.values()):
        try:
            for p in parse(d):
                r.disks[p.name] = p
        except Exception as err:
            d.error = str(err)
            d.table = "invalid"
            r.log("ERROR", d.name + " partition: " + d.error)
    import pyhal
    from kernel import elf

    installed = not pyhal.app(7) and elf.available() and pyhal.app(0, 0, 5) == b"root="
    if getattr(r, "flags", 0) & 16:
        return
    for d in r.disks.values():
        if d.table in ("GPT", "MBR", "invalid"):
            continue
        try:
            b = d.read_blocks(0)
            if installed:
                continue
            if b[82:90] != b"FAT32   ":
                continue
            d.fstype = "fat32"
            if b[71:82].rstrip() != b"PYOSDATA":
                continue
            vol = FAT(d)
            if f.persistent or not trusted(vol):
                continue
            f.mount("/home", vol)
            f.persistent = vol
            r.log("INFO", d.name + " mounted at /home")
            for key in ("hostname", "desktop.conf", "display.cfg"):
                path = "/home/" + key
                if f.exists(path) and f.stat(path)["size"] <= 128:
                    value = f.read(path)
                    if key == "hostname":
                        name = value.strip()
                        if not 1 <= len(name) <= 63 or not all(
                            ch.isalpha() or ch.isdigit() or ch in ".-" for ch in name
                        ):
                            continue
                        c.env["HOSTNAME"] = name
                    f.write("/etc/" + key, value)
        except Exception as err:
            d.error = str(err)
            r.log("ERROR", d.name + " storage: " + d.error)
