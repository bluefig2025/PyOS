"""Use QEMU's USB ECM configuration with a non-default DHCP network."""
import http.server
import re
import threading
import time
from unittest.mock import patch
import test_boot
from test_boot import Guest
from tools.run import command


class Response(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200, "usb-network-ok")
        self.end_headers()


def usb_guest(*args, **kwargs):
    kwargs["network"] = False
    cmd = command(*args, **kwargs)
    cmd[cmd.index("qemu-xhci,id=xhci")] += ",p2=8,p3=8"
    i = cmd.index("-net")
    cmd[i:i+2] = ["-netdev", "user,id=test,net=192.168.91.0/24"]
    cmd.extend(["-device", "usb-net,bus=xhci.0,netdev=test"])
    return cmd


def test():
    with (http.server.HTTPServer(("127.0.0.1", 0), Response) as server,
          patch.object(test_boot, "command", usb_guest)):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with Guest("usb", label="usb-network", graphical=True) as g:
                g.cmd("pyhardware --usb", "usb-ecm")
                for _ in range(50):
                    info = g.cmd("netinfo")
                    if "192.168.91.15/24" in info:
                        break
                    time.sleep(.1)
                g.contains(info, "gateway 192.168.91.2 DNS 192.168.91.3")
                g.cmd("cat /etc/resolv.conf", "nameserver 192.168.91.3")
                response = g.cmd("python3 -c \"import urllib.request as u;print(u.urlopen('http://192.168.91.2:%d/',timeout=8).reason)\""
                                 % server.server_port)
                for _ in range(10):
                    pid = re.search(r"PID (\d+) still running", response)
                    if not pid:
                        break
                    response = g.cmd("wait " + pid.group(1))
                g.contains(response, "\nusb-network-ok\n")
                g.power("shutdown")
                print("PASS USB ECM, DHCP address, route, resolver and HTTP")
        finally:
            server.shutdown()


if __name__ == "__main__":
    test()
