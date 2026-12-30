"""One bounded JSON-lines journal writer owned by PyInit."""

import os, json, time
from unitfiles import read


class Journal:
    def __init__(self):
        self.boot = os.urandom(16).hex()
        self.path = (
            "/var/log/journal" if " / ext2 rw " in read("/proc/mounts") else "/run/log/journal"
        )
        os.makedirs(self.path, exist_ok=True)
        self.current = self.path + "/current"
        self.last = ""
        self.kernel()

    def log(self, unit, message, pid=None, priority=6, uid=0, gid=0):
        data = dict(
            timestamp=time.time(),
            monotonic_ns=time.monotonic_ns(),
            boot_id=self.boot,
            pid=pid,
            uid=uid,
            gid=gid,
            unit=unit,
            priority=priority,
            message=str(message)[:1024],
        )
        if os.path.exists(self.current) and os.path.getsize(self.current) >= 131072:
            for i in (2, 1, 0):
                old = self.current + ("." + str(i) if i else "")
                if os.path.exists(old):
                    os.replace(old, self.current + "." + str(i + 1))
        with open(self.current, "a") as stream:
            stream.write(json.dumps(data) + "\n")

    def kernel(self):
        lines = read("/proc/kmsg").splitlines()
        for msg in lines[lines.index(self.last) + 1 if self.last in lines else 0 :]:
            self.log("kernel", msg, None, 3 if "ERROR" in msg else 6)
        if lines:
            self.last = lines[-1]

    def sync(self):
        with open(self.current) as f:
            os.fsync(f.fileno())

    def query(self, args):
        entries = []
        size = 0
        for suffix in (".3", ".2", ".1", ""):
            path = self.current + suffix
            if not os.path.exists(path):
                continue
            size += os.path.getsize(path)
            with open(path) as stream:
                for line in stream:
                    try:
                        r = json.loads(line)
                        if isinstance(r, dict) and all(
                            k in r
                            for k in (
                                "boot_id",
                                "unit",
                                "priority",
                                "message",
                                "pid",
                                "monotonic_ns",
                            )
                        ):
                            entries.append(r)
                    except ValueError:
                        pass
        boots = list(dict.fromkeys(r["boot_id"] for r in entries))
        output = False
        while args:
            opt = args.pop(0)
            if opt == "--disk-usage":
                return str(size) + " bytes"
            if opt == "--list-boots":
                return "\n".join(boots)
            if opt == "-b":
                boot = boots[-2] if args and args[0] == "-1" and args.pop(0) else self.boot
                entries = [e for e in entries if e["boot_id"] == boot]
            elif opt in ("-k", "-u"):
                unit = "kernel" if opt == "-k" else args.pop(0)
                entries = [e for e in entries if e["unit"] == unit]
            elif opt == "-o" and args.pop(0) == "json":
                output = True
            elif opt.startswith("--priority="):
                level = [
                    "emerg",
                    "alert",
                    "crit",
                    "error",
                    "warning",
                    "notice",
                    "info",
                    "debug",
                ].index(opt.split("=")[1])
                entries = [e for e in entries if e["priority"] <= level]
            else:
                raise ValueError("unsupported filter " + opt)
        return "\n".join(
            (
                json.dumps(e)
                if output
                else f"{e['monotonic_ns']//1000000} {e['unit']}[{e['pid']}] {e['message']}"
            )
            for e in entries[-100:]
        )[-64000:]
