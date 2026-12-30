#!/bin/python
"""Python-native streams, process and hardware queries."""
import os, sys


def text(path):
    with open(path) as f:
        return f.read()


def streams(files):
    for path in files or ["-"]:
        if path == "-":
            yield from sys.stdin.buffer
        else:
            with open(path, "rb") as f:
                yield from f


def run(tool, args):
    if tool in ("loginctl", "timedatectl", "resolvectl", "networkctl"):
        tool = "py" + tool
    if tool == "pyloginctl" and args == ["list-users"]:
        for row in text("/etc/passwd").splitlines():
            print(row.split(":")[2], row.split(":")[0])
        return
    if tool == "pytimedatectl":
        from datetime import datetime
        from zoneinfo import ZoneInfo, available_timezones

        if args == ["list-timezones"]:
            print("\n".join(sorted(available_timezones())))
            return
        if args[:1] == ["set-timezone"] and len(args) == 2:
            if os.getuid():
                raise PermissionError("administrator required")
            if args[1] not in available_timezones():
                raise ValueError("unknown time zone")
            with open("/etc/timezone", "w") as f:
                f.write(args[1] + "\n")
        elif args not in ([], ["status"]):
            raise ValueError("unsupported command")
        zone = text("/etc/timezone").strip()
        print("UTC", datetime.now(ZoneInfo("UTC")).isoformat())
        print(zone, datetime.now(ZoneInfo(zone)).isoformat())
        return
    if tool == "pyresolvectl" and len(args) == 2 and args[0] == "query":
        import socket

        for ip in sorted({r[4][0] for r in socket.getaddrinfo(args[1], None)}):
            print(ip)
        return
    reports = {
        "ps": "processes",
        "pyhtop": "processes",
        "lsblk": "partitions",
        "mount": "mounts",
        "pynetworkctl": "netinfo",
        "pyloginctl": "sessions",
        "pydevctl": "devices",
    }
    if tool in reports:
        if args and args not in (["status"], ["list-sessions"]):
            raise ValueError("unsupported arguments")
        print(text("/proc/" + reports[tool]), end="")
    elif tool == "pyresolvectl":
        if args and args != ["status"]:
            raise ValueError("expected status")
        print(text("/etc/resolv.conf"))
    elif tool == "df":
        if args not in ([], ["-h"]):
            raise ValueError("df [-h]")
        print("Filesystem   Size   Free   Mounted on")
        for row in text("/proc/mounts").splitlines():
            device, path, kind, *_ = row.split()
            v = os.statvfs(path)

            def size(n):
                b = n * v.f_frsize
                return ("%.1fM" % (b / 1048576)) if args else str(b // 1024)

            print(device, size(v.f_blocks), size(v.f_bavail), path)
    elif tool == "pyfind":
        if len(args) > 1:
            raise ValueError("pyfind [directory]")

        def error(e):
            raise e

        for root, folders, files in os.walk(args[0] if args else ".", onerror=error):
            print(root)
            for name in sorted(files):
                print(os.path.join(root, name))
    elif tool in ("pycurl", "pywget"):
        import urllib.request

        if len(args) != (1 if tool == "pycurl" else 2) or not args[0].startswith(
            ("https://", "http://")
        ):
            raise ValueError("expected URL and, for pywget, destination")
        with urllib.request.urlopen(args[0], timeout=10) as src:
            dest = sys.stdout.buffer if tool == "pycurl" else open(args[1], "xb")
            try:
                while chunk := src.read(32768):
                    dest.write(chunk)
            finally:
                if tool == "pywget":
                    dest.close()
    elif tool == "pywc":
        l = w = b = 0
        for line in streams(args):
            l += line.count(b"\n")
            w += len(line.split())
            b += len(line)
        print(l, w, b)
    elif tool == "pygrep":
        import re

        if not args:
            raise ValueError("pygrep PATTERN [FILE...]")
        pat = re.compile(args.pop(0).encode())
        hit = False
        for line in streams(args):
            if pat.search(line):
                sys.stdout.buffer.write(line)
                hit = True
        return int(not hit)
    elif tool in ("pycat", "pyhead", "pytail"):
        from collections import deque
        from itertools import islice

        n = 10
        if tool != "pycat" and args and args[0] == "-n":
            n = int(args[1])
            args = args[2:]
            if not 0 <= n <= 100000:
                raise ValueError("line count")
        if any(a.startswith("-") and a != "-" for a in args):
            raise ValueError("unsupported option")
        rows = streams(args)
        if tool == "pyhead":
            rows = islice(rows, n)
        elif tool == "pytail":
            rows = deque(rows, n)
        for line in rows:
            sys.stdout.buffer.write(line)
    else:
        raise ValueError("unknown utility")


if __name__ == "__main__":
    try:
        sys.exit(run(os.path.basename(sys.argv[0]), sys.argv[1:]))
    except Exception as e:
        print(sys.argv[0], e, file=sys.stderr)
        sys.exit(2)
