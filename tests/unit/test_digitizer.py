"""Synthetic resource templates and HID reports, without physical I/O."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from drivers.digitizer import Reports
from drivers.rull_touch import Touch, candidate, precision_command, word
from kernel import pci
from kernel.acpi import i2c_resources
from pyinput import Input


def template(name=b"ELAN9004", address=16):
    def package(contents):
        size = len(contents) + 2
        return bytes((64 | (size & 15), size >> 4)) + contents

    serial = bytes.fromhex("01 00 01 02 00 00 01 06 00 80 1a 06 00")
    serial += word(address) + b"\\_SB.PCI0.I2C1\0"
    buf = b"\x8e" + word(len(serial)) + serial + b"\x79\0"
    obj = b"ELAN\x08_HID\x0d" + name + b"\0\x08_CRS\x11" + package(b"\x0b" + word(len(buf)) + buf)
    return bytes(36) + b"\x5b\x82" + package(obj)


TOUCH = bytes.fromhex(
    "05 0d 09 04 a1 01 85 07 09 42 15 00 25 01 75 01 95 01 81 02 "
    "75 07 81 03 05 01 09 30 09 31 26 ff 0f 75 10 95 02 81 02 c0"
)
MOUSE = bytes.fromhex(
    "05 01 09 02 a1 01 05 09 19 01 29 03 75 01 95 03 81 02 75 05 95 01 81 03 "
    "05 01 09 30 09 31 15 81 25 7f 75 08 95 02 81 06 c0"
)

# Two bits for tip/confidence, six bits of ID, 16-bit X/Y.
FINGER = bytes.fromhex(
    "05 0d 09 22 a1 02 09 42 09 47 25 01 75 01 95 02 81 02 "
    "09 51 25 3f 75 06 95 01 81 02 "
    "05 01 09 30 09 31 26 ff 0f 75 10 95 02 81 02 c0"
)


def descriptor(slots=2):
    return (bytes.fromhex("05 0d 09 05 a1 01 85 05") + slots * FINGER + bytes.fromhex(
        "05 0d 09 54 25 0a 75 08 95 01 81 02 09 56 81 02 c0 "
        "09 0e a1 01 85 10 09 52 25 03 75 08 95 01 b1 02 c0"
    ))


def point(i, x, y, flags=3):
    return bytes((i << 2 | flags,)) + word(x) + word(y)


class DigitizerTests(unittest.TestCase):
    def test_precision_is_a_dedicated_feature(self):
        d = Reports(descriptor(), False)
        self.assertEqual(d.input_mode, 16)
        self.assertEqual(precision_command(12, 14, 16), bytes.fromhex("0c 00 3f 03 10 0e 00 04 00 10 03"))
        self.assertEqual(precision_command(12, 14, 4), bytes.fromhex("0c 00 34 03 0e 00 04 00 04 03"))
        self.assertIsNone(Reports(descriptor(), True).input_mode)
        self.assertIsNone(Reports(descriptor()[:-1] + bytes.fromhex("b1 03 c0"), False).input_mode)
        self.assertIsNone(Reports(MOUSE, False).input_mode)

    def test_hybrid_and_parallel_agree(self):
        a, b = point(7, 2500, 3000), point(2, 100, 4095)
        p = Reports(descriptor(), False)
        both = p.decode(bytes([5]) + a + b + bytes([2, 4]))
        self.assertEqual(both, ("contacts", ((2, 1600, 65535), (7, 40009, 48010)), False, 0))
        h = Reports(descriptor(1), False)
        self.assertIsNone(h.decode(bytes([5]) + a + bytes([2, 4])))
        self.assertEqual(h.decode(bytes([5]) + b + bytes([0, 4])), both)
        self.assertEqual(h.max_seen, 2)
        self.assertIsNone(h.decode(bytes([5]) + a + bytes([2, 5])))
        self.assertIsNone(h.decode(bytes([5]) + b + bytes([0, 6])))
        self.assertIsNone(h.pending)
        self.assertIsNone(h.decode(bytes([5]) + a + bytes([255, 7])))

    def test_scroll_reorder_lift_no_drift(self):
        mouse = Input(1024, 768)
        def send(*contacts):
            return mouse.decode(("contacts", contacts, False, 0), 50)
        self.assertFalse(send((1, 10000, 10000), (2, 25000, 10000)))
        wheel, = send((2, 25000, 14500), (1, 10000, 14500))
        self.assertEqual((wheel.kind, wheel.dx, wheel.dy), ("MOUSE_WHEEL", 0, 2))
        self.assertFalse(send((1, 25000, 16000)))
        self.assertFalse(send((1, 32000, 20000)))
        self.assertFalse(send())
        self.assertEqual((mouse.mouse.x, mouse.mouse.y), (512, 384))
        send((1, 10000, 10000), (2, 25000, 10000))
        wheel, = send((1, 8000, 10001), (2, 23000, 10001))
        self.assertEqual((wheel.dx, wheel.dy), (-1, 0))

    def test_tap_and_palm(self):
        mouse = Input(1024, 768)
        points = ((1, 10000, 10000), (2, 25000, 10000))
        up = ("contacts", (), False, 0)
        mouse.decode(("contacts", points, False, 0), 10)
        self.assertEqual([(e.kind, e.button) for e in mouse.decode(up, 150)],
                         [("MOUSE_DOWN", 2), ("MOUSE_UP", 2)])
        mouse.decode(("contacts", points, False, 0), 200)
        self.assertFalse(mouse.decode(up, 600))
        packet = bytes([5]) + point(2, 500, 200, 1) + point(3, 200, 400) + bytes([2, 1])
        report = Reports(descriptor(), False).decode(packet)
        self.assertTrue(report[2])
        self.assertFalse(mouse.decode(report, 650))
        self.assertFalse(mouse.decode(up, 700))

    def test_controller_without_function_zero(self):
        reads = []

        def absent(device, offset, width):
            reads.append(device.name)
            return 65535

        with patch.dict("sys.modules", pyhal=SimpleNamespace()), patch.object(pci.Function, "config", absent):
            self.assertEqual(pci.scan(None, {"i2c": i2c_resources(template())}), [])
        self.assertEqual([key for key in reads if not key.endswith(".0")], ["00:15.1"])

    def test_poll_stops_after_three_invalid_packets(self):
        device = Touch.__new__(Touch)
        now = [0]
        device.hw = SimpleNamespace(ticks_ms=lambda: now[0])
        device.registry = SimpleNamespace(log=lambda *args: None)
        device.hid, device.length = "test", 8
        device.disabled = False
        device.errors = device.next_poll = device.fast_until = 0
        device.transfer = lambda *args: word(9) + bytes(6)
        for now[0] in (0, 250):
            self.assertIsNone(device.poll())
        now[0] = 500
        self.assertEqual(device.poll(), ("cancel", -1, -1, 0))
        self.assertTrue(device.disabled)

    def test_resource_and_controller_must_agree(self):
        d = SimpleNamespace(vendor=0x8086, product=0x54E9, name="00:15.1")
        rows = i2c_resources(template())
        self.assertEqual(rows, [("I2C1", "ELAN9004", 16, 400000)])
        self.assertEqual(candidate(d, rows), ("I2C1", "ELAN9004", 16, 1))
        self.assertIsNone(candidate(d, i2c_resources(template(address=64))))
        self.assertIsNone(candidate(d, rows + i2c_resources(template(b"GTCH7503", 64))))
        self.assertFalse(i2c_resources(template()[:-1]))
        d.product = 0x54E8
        self.assertIsNone(candidate(d, rows))

    def test_touch_coordinates_and_lift(self):
        reports = Reports(TOUCH, True)
        pointer = Input(800, 600)
        down = reports.decode(bytes.fromhex("07 01 ff 0f 00 00"))
        self.assertEqual([(e.kind, e.x, e.y) for e in pointer.decode(down, 1)],
                         [("MOUSE_MOVE", 799, 0), ("MOUSE_DOWN", 799, 0)])
        up = reports.decode(bytes.fromhex("07 00 00 00 00 00"))
        self.assertEqual(pointer.decode(up, 2)[0].kind, "MOUSE_UP")
        self.assertIsNone(reports.decode(b"\x07\x01"))
        self.assertIsNone(reports.decode(bytes(6)))

    def test_absolute_pad_motion_and_tap(self):
        pointer = Input(800, 600)
        pad = Reports(TOUCH, False)
        self.assertFalse(pointer.decode(pad.decode(bytes.fromhex("07 01 00 02 00 03")), 0))
        released = pad.decode(bytes.fromhex("07 00 00 00 00 00"))
        self.assertEqual([e.kind for e in pointer.decode(released, 100)],
                         ["MOUSE_DOWN", "MOUSE_UP"])
        pointer.decode(("pad", 1000, 2000, 0), 200)
        self.assertGreater(pointer.decode(("pad", 9000, 2000, 0), 250)[0].x, 400)
        self.assertFalse(pointer.decode(released, 300))

    def test_relative_button_and_signed_motion(self):
        sample = Reports(MOUSE, False).decode(bytes((1, 251, 3)))
        self.assertEqual(sample, ("relative", -5, 3, 1))
        events = Input(100, 100).decode(sample, 1)
        self.assertEqual((events[-1].x, events[-1].y, events[-1].button), (45, 53, 1))

    def test_invalid_reports(self):
        for bad in (b"", b"\xfe", b"\x26\x01", b"\xb4", b"\x75\x20\x95\xff\x81\x02"):
            with self.assertRaises(ValueError):
                Reports(bad, True)

    def test_repeated_start_stop_and_fifo(self):
        tx, fifo = [], []
        def reg(off, *value):
            if value:
                self.assertEqual(off, 16)
                tx.append(value[0])
                if value[0] & 256:
                    fifo.append(len(tx))
            elif off == 0x70:
                return 2 | (8 if fifo else 0)
            elif off == 0x34:
                return 512 if tx and tx[-1] & 512 else 0
            elif off == 16:
                return fifo.pop(0)
            return 0

        device = Touch.__new__(Touch)
        device.hw = SimpleNamespace(ticks_ms=lambda: 0)
        device.reg = reg
        self.assertEqual(device.transfer(word(32), 3), bytes([3, 4, 5]))
        self.assertEqual(tx, [32, 0, 0x500, 0x100, 0x300])
        device.reg = lambda *args: 0
        with self.assertRaises(OSError):
            device.transfer(b"", 6)
