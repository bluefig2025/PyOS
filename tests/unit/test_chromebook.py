"""Fixtures for the read-only Chrome EC map and network enumeration."""
import struct
import unittest
from types import SimpleNamespace

from drivers.chrome_battery import Battery, decode, install
from drivers.usb_ecm import parse
from drivers.wireless import inventory
from kernel.devices import Resources
from kernel.vfs import RAMFS


class Controller:
    def __init__(self):
        self.io = bytearray(256)
        self.io[0x20:0x22] = b"EC"
        self.io[0x24] = 2
        struct.pack_into("<8I", self.io, 0x40, 11950, 1040, 2450, 6, 5500, 11400, 4900, 135)
        self.now = 0
        self.reads = []

    def board_info(self):
        return "Google", "Rull"

    def ticks_ms(self):
        return self.now

    def port(self, addr, width):
        assert width == 1 and 0x920 <= addr < 0x960
        self.reads.append(addr)
        return self.io[addr - 0x900]


class ChromebookTests(unittest.TestCase):
    def setUp(self):
        self.hw = Controller()
        self.r = SimpleNamespace(flags=128, acpi={}, resources=Resources())

    def test_unplugged_to_charging(self):
        batt = Battery(self.hw, self.r)
        self.assertEqual(batt.read()["capacity"], 50)
        self.assertEqual(batt.read()["status"], "Discharging")
        n = len(self.hw.reads)
        self.hw.io[0x4c] = 11
        self.assertEqual(batt.read()["online"], 0)
        self.assertEqual(len(self.hw.reads), n)
        self.hw.now = 2000
        self.assertEqual(batt.read()["status"], "Charging")
        self.assertEqual(batt.read()["online"], 1)
        self.assertEqual(batt.read()["charge_full"], 4900000)
        self.assertEqual(batt.read()["voltage_now"], 11950000)

    def test_sysfs(self):
        fs = RAMFS()
        fs.mkdir("/sys")
        fs.mkdir("/sys/class")
        install(fs, Battery(self.hw, self.r))
        self.assertEqual(fs.read("/sys/class/power_supply/BAT0/capacity"), "50\n")
        self.assertEqual(fs.read("/sys/class/power_supply/AC/online"), "0\n")
        with self.assertRaises(OSError):
            fs.write("/sys/class/power_supply/BAT0/capacity", "99")

    def test_no_ec_and_bad_data(self):
        self.hw.io[0x20] = 0xff
        batt = Battery(self.hw, self.r)
        self.assertFalse(batt.version)
        self.assertFalse(self.r.resources.items)
        self.assertNotIn("capacity", batt.read())
        for flags in (0, 1, 0x22, 0x42, 14):
            self.assertNotIn("capacity", decode(flags, 12000, 1, 9, 10, 10, 1))
        for full in (0, 65535, 0xffffffff):
            self.assertNotIn("capacity", decode(3, 12000, 0, 9, 10, full, 1))
        self.assertEqual(decode(3, 12000, 0, 10, 10, 10, 1)["status"], "Full")
        self.assertEqual(decode(6, 12000, 1, 0, 10, 10, 1)["capacity"], 0)

    def test_torn_snapshot(self):
        batt = Battery(self.hw, self.r)
        def change():
            self.hw.io[0x48] += 1
            return self.hw.io[0x40:0x60]
        batt.sample = change
        self.assertIn("unstable", batt.read()["error"])

    def test_wireless_only_enabled(self):
        dev = SimpleNamespace(name="00:14.3", vendor=0x8086, product=0x54f0,
                              code=0x028000, subsystem=0x02448086, rev=1, driver=None,
                              state="UNBOUND", command=0, bars={0: ("mmio", 0xd0000000)}, caps=[])
        result, = inventory([dev], self.hw, self.r.resources)
        self.assertEqual(result["subsystem"], "8086:0244")
        self.assertNotIn("rf_id", result)
        dev.command = 2
        self.hw.iomap = lambda base, size: base
        self.hw.reg = lambda base, width: {0x24: 0x08000000, 0x28: 0x34, 0x9c: 0x10d000}[base & 4095]
        result, = inventory([dev], self.hw, self.r.resources)
        self.assertEqual(result["rf_id"], "0010d000")
        self.assertIsNone(result["driver"])
        self.assertFalse(self.r.resources.items)

    def test_ecm_alternate_interface(self):
        data = bytearray.fromhex(
            "09 02 00 00 02 01 00 80 32 09 04 00 00 01 02 06 00 00 "
            "05 24 06 00 01 0d 24 0f 04 00 00 00 00 ea 05 00 00 00 "
            "09 04 01 00 00 0a 00 00 00 09 04 01 01 02 0a 00 00 00 "
            "07 05 82 02 00 02 00 07 05 03 02 00 02 00")
        data[2] = len(data)
        self.assertEqual(parse(data), (0, 1, 1, 4, {5:(6,512,0), 6:(2,512,0)}))
        with self.assertRaises(ValueError):
            parse(data[:-1])
        data[15] = 2
        self.assertIsNone(parse(data))
