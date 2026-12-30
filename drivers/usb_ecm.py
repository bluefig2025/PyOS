"""CDC Ethernet Control Model for directly connected USB network bridges."""

from kernel.binary import u


def parse(desc):
    if len(desc) < 9 or desc[:2] != b"\x09\x02" or u(desc, 2, 2) != len(desc):
        raise ValueError("USB configuration size")
    interfaces = {}
    key = None
    offset = 0
    while offset < len(desc):
        size = desc[offset]
        if size < 2 or offset + size > len(desc):
            raise ValueError("USB descriptor bounds")
        item = desc[offset:offset+size]
        offset += size
        if item[1] == 4:
            if size < 9:
                raise ValueError("USB interface bounds")
            key = (item[2], item[3])
            if key in interfaces:
                raise ValueError("duplicate USB interface")
            interfaces[key] = [item]
        elif key is not None:
            interfaces[key].append(item)
    for (control, alt), items in interfaces.items():
        if alt or items[0][5:8] != b"\x02\x06\x00":
            continue
        mac = data = None
        for item in items[1:]:
            if item[1:3] == b"\x24\x06" and len(item) >= 5 and item[3] == control:
                data = item[4]
            if item[1:3] == b"\x24\x0f" and len(item) >= 13 and u(item, 8, 2) >= 1514:
                mac = item[3]
        if not mac or data is None:
            continue
        for (interface, setting), group in interfaces.items():
            if interface != data or group[0][5:8] != b"\x0a\0\0":
                continue
            endpoints = {}
            for item in group[1:]:
                if item[1] != 5 or len(item) < 7 or item[3] & 3 != 2:
                    continue
                addr, packet = item[2], u(item, 4, 2)
                if not addr & 15 or addr & 112 or packet not in (8,16,32,64,512,1024):
                    raise ValueError("invalid ECM endpoint")
                ep = (addr & 15) * 2 + (addr >> 7)
                endpoints[ep] = (6 if ep & 1 else 2, packet, 0)
            if len(endpoints) == 2 and sum(ep & 1 for ep in endpoints) == 1:
                return control, data, setting, mac, endpoints


class Ethernet:
    name = "usb-ecm"
    dynamic = True
    started = False
    rx = tx = 0

    def __init__(self, dev, config):
        import pyhal
        from drivers import virtnet

        self.hw, self.dev, self.r = pyhal, dev, dev.host.registry
        control, data, setting, mac, endpoints = config
        raw = dev.control(128, 6, 0x300 | mac, 0x409, 26)
        if raw[:2] != b"\x1a\x03" or any(raw[3::2]):
            raise ValueError("ECM MAC string")
        self.mac = bytes.fromhex(raw[2::2].decode("ascii"))
        if len(self.mac) != 6 or not any(self.mac) or self.mac[0] & 1:
            raise ValueError("invalid ECM MAC")
        if setting:
            dev.control(1, 11, setting, data)
        dev.control(0x21, 0x43, 0x0c, control)  # directed and broadcast
        self.tx_ep = next(ep for ep in endpoints if not ep & 1)
        self.packet = endpoints[self.tx_ep][1]
        self.out_buf = dev.host.alloc()
        dev.ep = next(ep for ep in endpoints if ep & 1)
        dev.length = 2048
        dev.mode = "usb-ecm"
        dev.report = self.receive
        dev.release = self.disconnect
        pyhal.net(0, self.mac, 1)
        dev.queue()
        self.started = True
        virtnet.adapter = self

    def receive(self, packet):
        if self.started and 14 <= len(packet) <= 1518:
            self.hw.net(1, packet)
            self.rx += 1

    def disconnect(self):
        self.started = False

    def poll(self):
        self.dev.host.poll()
        for _ in range(8):
            if not self.started:
                break
            packet = self.hw.net(2)
            if packet is None:
                break
            self.out_buf.write(0, packet)
            self.dev.transfer(self.tx_ep, self.out_buf.base, len(packet))
            if not len(packet) % self.packet:
                self.dev.transfer(self.tx_ep, self.out_buf.base, 0)
            self.tx += 1
