import unittest
from kernel.acpi import literal_ids


class FirmwareTests(unittest.TestCase):
    def test_aml_hints(self):
        data = bytes(36) + b"\x08_HID\x0dPNP0C50\0\x08_HID\x0dGOOG0004\0\x08_HID\x0d?"
        self.assertEqual(literal_ids(data), ["GOOG0004", "PNP0C50"])
        self.assertEqual(literal_ids(bytes(36) + b"\x08_HID\x0c\x41\xd0\x0c\x0a"), ["PNP0C0A"])
        self.assertFalse(literal_ids(data[:39]))
