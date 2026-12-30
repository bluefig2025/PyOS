"""Watch actual kernel snapshots and report transitions to the service pipe."""

import sys, time
from unitfiles import read

paths = {
    "devices": "/proc/devices",
    "network": "/proc/netinfo",
    "sessions": "/proc/sessions",
    "clock": "/etc/timezone",
}
name = sys.argv[1]
last = None
while True:
    value = read(paths[name])
    if value != last:
        if last is None:
            print(name, value, flush=True)
        else:
            old = set(last.splitlines())
            new = set(value.splitlines())
            for k in sorted(new - old):
                print("added", k, flush=True)
            for k in sorted(old - new):
                print("removed", k, flush=True)
        last = value
    time.sleep(2)
