"""Opt-in live IPv6 check. Never silently fall back to an IPv4 connection."""

import os
from unittest.mock import patch
from guest import Guest

with patch.dict(os.environ, NETWORK="1"), Guest(label="ipv6-live") as g:
    g.cmd("netinfo", "fec0::15")
    result = g.cmd(
        """python3 -c "import socket,ssl;s=socket.socket(socket.AF_INET6);s.settimeout(8);s.connect(('2606:4700:4700::1111',443));t=ssl.create_default_context().wrap_socket(s,server_hostname='one.one.one.one');t.sendall(b'HEAD / HTTP/1.1\\r\\nHost: one.one.one.one\\r\\nConnection: close\\r\\n\\r\\n');print(t.getpeername(),t.recv(64))" """
    )
    print(result)
    g.power("shutdown")
    assert "b'HTTP/1." in result, "No verified external IPv6 HTTPS response"
