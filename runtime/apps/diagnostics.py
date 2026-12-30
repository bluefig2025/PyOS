#!/bin/python
"""Query the same procfs providers from a user process."""

import json, os, sys, time


def read(name):
    with open("/proc/" + name) as f:
        return f.read()


args = sys.argv[1:]
if os.path.basename(sys.argv[0]) == "pyhardware":
    data = json.loads(read("pyhardware"))
    if args and args != ["--json"]:
        if any(not a.startswith("--") or a[2:] not in data for a in args):
            sys.exit("pyhardware --json or --" + " --".join(data))
        data = {a[2:]: data[a[2:]] for a in args}
    print(json.dumps(data, indent=None if args == ["--json"] else 2))
else:
    name = args[0] if args else "top"
    if name in "top boot scheduler graphics io interrupts memory processes".split():
        print(read("pyperf-" + name), end="")
    elif name == "record":
        with open("pyperf.log", "x") as out:
            for i in range(8):
                out.write("t=%f\n" % time.monotonic())
                for key in ("scheduler", "top", "graphics", "io", "memory"):
                    out.write(read("pyperf-" + key)[:4096])
                time.sleep(0.25)
        print("Saved pyperf.log")
    elif name == "report":
        with open("pyperf.log") as f:
            print(f.read(180224))
    else:
        sys.exit("pyperf top|boot|scheduler|graphics|io|interrupts|memory|processes|record|report")
