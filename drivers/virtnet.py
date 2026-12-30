"""VirtIO 1.0 Ethernet. Split queues are serviced outside IRQ context."""

import pyhal
from drivers.virtio import Transport
from kernel.dma import Buffer
from kernel.binary import u
from kernel.devices import wait
import struct

adapter = None


class Queue:
    def __init__(self, transport, index):
        self.index = index
        c, r = transport.common, transport.reg
        r(c + 22, 2, index)
        if r(c + 24, 2) < 32:
            raise OSError("small network queue")
        offset = r(c + 30, 2) * transport.mult
        if offset + 2 > transport.notify_len:
            raise OSError("invalid queue doorbell")
        self.notify = transport.notify + offset
        b = self.buf = Buffer(transport.r, transport.d.name, 8192 + 32 * 2048)
        self.used = self.avail = 0
        b.write(2048, b"\x01\x00")
        r(c + 24, 2, 32)
        for field, off in ((32, 0), (40, 2048), (48, 4096)):
            r(c + field, 4, b.base + off)
            r(c + field + 4, 4, 0)
        pyhal.fence()
        r(c + 28, 2, 1)

    def post(self, slot, length):
        b = self.buf
        b.write(
            slot * 16,
            struct.pack("<QIHH", b.base + 8192 + 2048 * slot, length, 0 if self.index else 2, 0),
        )
        b.write(2052 + 2 * (self.avail % 32), struct.pack("<H", slot))
        self.avail = (self.avail + 1) & 65535
        pyhal.fence()
        b.write(2050, struct.pack("<H", self.avail))

    def kick(self):
        pyhal.fence()
        pyhal.reg(self.notify, 2, self.index)

    def ready(self):
        return u(self.buf.read(4098, 2), 0, 2) != self.used

    def take(self):
        pyhal.fence()
        slot, n = struct.unpack("<II", self.buf.read(4100 + 8 * (self.used % 32), 8))
        self.used = (self.used + 1) & 65535
        if slot >= 32 or n > 2048:
            raise OSError("invalid packet completion")
        return slot, n


class VirtNet(Transport):
    name = "virtio-net"
    dynamic = False
    rx = tx = 0

    @staticmethod
    def match(d):
        return d.vendor == 0x1AF4 and d.product == 0x1041 and adapter is None

    def start(self):
        global adapter
        self.start_transport(32)
        if not self.features & 32:
            raise OSError("no MAC address")
        self.mac = bytes(self.reg(self.cfg + i, 1) for i in range(6))
        self.receive.kick()
        pyhal.net(0, self.mac)
        adapter = self

    def setup_queues(self):
        self.receive = Queue(self, 0)
        self.send = Queue(self, 1)
        for i in range(32):
            self.receive.post(i, 2048)

    def poll(self):
        q = self.receive
        for _ in range(32):
            if not q.ready():
                break
            slot, n = q.take()
            if 26 <= n <= 1530:
                pyhal.net(1, q.buf.read(8192 + slot * 2048 + 12, n - 12))
                self.rx += 1
            q.post(slot, 2048)
            q.kick()
        q = self.send
        for _ in range(64):
            packet = pyhal.net(2)
            if packet is None:
                break
            q.buf.write(8192, bytes(12) + packet)
            q.post(0, len(packet) + 12)
            q.kick()
            wait(q.ready, "network transmit", 250)
            q.take()
            self.tx += 1
        self.reg(self.isr, 1)

    def quiesce(self):
        global adapter
        super().quiesce()
        if adapter is self:
            adapter = None


def poll():
    if adapter and adapter.started:
        try:
            adapter.poll()
        except Exception as err:
            adapter.started = False
            adapter.r.log("ERROR", "Network stopped: " + str(err))


def report():
    if not adapter or not adapter.started:
        return "offline\n"
    if adapter.dynamic:
        raw = pyhal.net(11)
        ip, mask, gw, dns = [".".join(map(str, raw[i:i+4])) for i in range(0,16,4)]
        if ip == "0.0.0.0":
            return adapter.name + " waiting for DHCP\n"
        bits = int.from_bytes(raw[4:8], "big").bit_count()
        addresses = "%s/%d gateway %s DNS %s" % (ip, bits, gw, dns)
    else:
        addresses = "10.0.2.15/24 fec0::15/64 gateway 10.0.2.2 DNS 10.0.2.3"
    return "%s %s %s\n" % (adapter.name, adapter.mac.hex(":"), addresses)


def resolver():
    dns = pyhal.net(11)[12:16]
    return "nameserver " + ".".join(map(str, dns)) + "\n" if any(dns) else ""


def info(argv, c):
    if not adapter or not adapter.started:
        c.stdout.write("Network offline. Check pyhardware --wifi --usb.\n")
    else:
        c.stdout.write(report().strip() + " RX %d TX %d\n" % (adapter.rx, adapter.tx))
