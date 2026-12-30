#!/bin/python
import socket, sys, os, json


def request(argv):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(8)
        s.connect("/run/pyinit/control")
        s.sendall(json.dumps([1, argv]).encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(32768)
            if not chunk or len(data) > 196608:
                raise ValueError("invalid PyInit reply")
            data += chunk
        return json.loads(data)


if __name__ == "__main__":
    args = [os.path.basename(sys.argv[0]), *sys.argv[1:]]
    if args[0] in ("reboot", "poweroff", "shutdown"):
        if len(args) != 1:
            sys.exit("Usage: " + args[0])
        # PyInit checks the Unix peer credentials before requesting a reset.
        args = ["pyctl", "reboot" if args[0] == "reboot" else "poweroff"]
    if args[0] in ("pyjournal", "journalctl") and "-f" in args:
        import time

        args.remove("-f")
        old = []
        while True:
            code, message = request(args)
            if code:
                break
            lines = message.splitlines()
            overlap = min(len(old), len(lines))
            while overlap and old[-overlap:] != lines[:overlap]:
                overlap -= 1
            for line in lines[overlap:]:
                print(line, flush=True)
            old = lines
            time.sleep(1)
    else:
        code, message = request(args)
    print(message, file=sys.stderr if code else sys.stdout)
    sys.exit(code)
