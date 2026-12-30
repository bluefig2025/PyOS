"""One request on a listening UNIX descriptor supplied by PyInit."""

import socket, os

assert os.getpid() == int(os.environ["LISTEN_PID"]) and os.environ["LISTEN_FDS"] == "1"
with socket.socket(fileno=3) as listener:
    with listener.accept()[0] as client:
        with open("/etc/os-release", "rb") as f:
            client.sendall(f.read())
