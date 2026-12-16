import unittest

from libraries.user.wire import pack, unpack
from gui import TextArea, Clipboard


class Messages(unittest.TestCase):
    def test_typed_messages(self):
        data = (True, False, None, -19, 2**63, "PyOS λ", [b"\x00\xff", {"a": 7}])
        self.assertEqual(unpack(pack(data)), data)

    def test_bounds(self):
        for data in (b"", b"\x80", b"\x03", b"\x04\x00\x02A", b"\x00\x00", b"\x07\x00\x01" * 16 + b"\x01"):
            with self.assertRaises(ValueError):
                unpack(data)
        for data in (b"x" * 65534, [1] * 4097, ["a" * 35000, b"b" * 35000]):
            with self.assertRaises(ValueError):
                pack(data)

    def test_large_document_undo(self):
        text = "abcdef\n" * 6000
        area, cb = TextArea(text), Clipboard()
        area.move(0)
        for c in "edited":
            area.edit(c, cb)
        self.assertEqual(area.text, "edited" + text)
        self.assertEqual(sum(len(item[1]) + len(item[2]) for item in area.undo), 6)
        for _ in range(6):
            area.edit("\x1a", cb)
        self.assertEqual(area.text, text)
        area.edit("\x19", cb)
        self.assertEqual(area.text, "e" + text)
        with self.assertRaises(ValueError):
            area.replace("z" * 60000)
        self.assertEqual(area.text, "e" + text)
