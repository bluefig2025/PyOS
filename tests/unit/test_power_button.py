"""Simulated fixed ACPI status, control, and firmware ownership."""

import unittest
from types import SimpleNamespace

from drivers.power_button import BUTTON, PowerButton
from kernel.devices import Registry
from pyinput import Input


class PowerButtonTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(events=0x600, control=0x604, event_bytes=4, control_bytes=2,
                        smi=0xb2, enable=2, flags=0, secondary=False)
        self.hw = Registry(None)
        self.hw.acpi = {"power": self.cfg}
        self.hw.flags = 0
        self.reg = {0x600: BUTTON | 1, 0x602: 0x20, 0x604: 0}
        self.writes = []
        self.clock = iter(range(1000))
        self.button = PowerButton(SimpleNamespace(port=self.port, ticks_ms=self.clock.__next__))

    def port(self, addr, width, value=None):
        if value is None:
            return self.reg[addr]
        self.writes.append((addr, width, value))
        if addr == 0xb2 and value == 2:
            self.reg[0x604] = 1
        elif addr == 0x600:
            self.reg[addr] &= ~value
        else:
            self.reg[addr] = value

    def test_handoff_ack_and_debounce(self):
        self.button.start(self.hw)
        self.assertEqual(self.writes, [(0xb2, 1, 2), (0x600, 2, BUTTON), (0x602, 2, 0x120)])
        self.assertFalse(self.button.poll(0))
        for now, expected in ((100, True), (200, False), (900, True)):
            self.reg[0x600] |= BUTTON
            self.assertEqual(self.button.poll(now), expected)
            self.assertEqual(self.reg[0x600], 1)
        self.assertEqual(self.button.count, 2)

    def test_timeout_and_unsupported_layouts(self):
        self.cfg["enable"] = 4
        self.button.start(self.hw)
        self.assertFalse(self.button.active)
        self.assertEqual(self.writes, [(0xb2, 1, 4)])
        self.writes.clear()
        for key, value in (("flags", 1 << 20), ("smi", 0x88), ("event_bytes", 8), ("control", 0)):
            self.hw.resources.release("power-button")
            self.hw.acpi["power"] = dict(self.cfg, **{key: value})
            self.button.start(self.hw)
            self.assertFalse(self.button.active)
        self.assertFalse(self.writes)

    def test_disabled_and_extended_key(self):
        self.hw.flags = 262144
        self.button.start(self.hw)
        self.assertFalse(self.button.active)
        self.assertFalse(self.writes)
        decoder = Input(800, 600)
        self.assertFalse(decoder.decode(0xe0, 0))
        self.assertEqual(decoder.decode(0x5e, 0)[0].key, "POWER")
