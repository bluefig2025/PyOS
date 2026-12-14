import unittest
from graphics import clip, Damage, Color, mono, inside, regular
from gui import TextArea, Clipboard, Layout, Button, Panel, RadioButton, Checkbox
from applications.calculator import calculate


class Graphics(unittest.TestCase):
    def test_clip_and_stride_edges(self):
        self.assertEqual(clip((-3, 2, 6, 6), (0, 0, 5, 5)), (0, 2, 3, 3))
        self.assertIsNone(clip((0, 0, 5, 5), (5, 3, 1, 1)))
        self.assertFalse(inside((0, 0, 3, 4), 3, 3))
        self.assertEqual(Color(1, 2, 3), 0x010203)

    def test_damage(self):
        d = Damage((0, 0, 50, 50))
        for r in [(-4, -4, 12, 12), (6, 6, 8, 8), (38, 30, 50, 70), (51, 3, 2, 1)]:
            d.add(r)
        self.assertEqual(d.rects, [(0, 0, 14, 14), (38, 30, 12, 20)])

    def test_metrics(self):
        self.assertEqual(mono.width("iW"), 16)
        self.assertGreater(regular.width("WWW"), regular.width("iii"))
        self.assertEqual(mono.glyph("Ω"), mono.glyph("?"))

    def test_layout_and_destroy(self):
        p = Panel((0, 0, 300, 200))
        a = p.add(Button("A", lambda: None))
        b = p.add(Button("B", lambda: None))
        Layout(False, 10, 5).apply(p.rect, [(a, 100), (b, 0)])
        self.assertEqual(b.rect, (115, 10, 175, 180))
        b.enabled = False
        self.assertIs(p.hit(130, 50), p)
        a.destroy()
        self.assertIs(p.hit(11, 11), p)

    def test_toggle_group(self):
        events = []
        group = []
        a = RadioButton("a", group, events.append)
        b = RadioButton("b", group, events.append)
        b.toggle()
        self.assertFalse(a.value)
        self.assertTrue(b.value)
        Checkbox("Enable", False, events.append).toggle()
        self.assertEqual(events, ["b", True])

    def test_text_editing(self):
        t = TextArea("hello\nworld")
        c = Clipboard()
        for k in ["UP", "HOME", "RIGHT"]:
            t.edit(k, c)
        t.edit("END", c, True)
        t.edit("\x18", c)
        self.assertEqual(c.text, "ello")
        t.edit("\x1a", c)
        self.assertEqual(t.text, "hello\nworld")
        t.edit("\x19", c)
        self.assertEqual(t.text, "h\nworld")
        c.clear()
        self.assertEqual(c.changes, 2)

    def test_decimal_parser(self):
        for expr, result in [
            ("3.5+2*4", "11.5"),
            ("1/3", "0.333333"),
            ("2--1", "3"),
            ("-.5*3", "-1.5"),
            ("0.1+0.2", "0.3"),
        ]:
            self.assertEqual(calculate(expr), result)
        for expr in ("1/0", "2*", "x", "1.1.2", "0.1234567", "1**2", ""):
            with self.assertRaises(ValueError):
                calculate(expr)


class Calendar(unittest.TestCase):
    def test_firmware_dates(self):
        import runpy
        from pathlib import Path

        clock = runpy.run_path(str(Path(__file__).resolve().parents[2] / "desktop" / "clock.py"))
        current = clock["current"]
        self.assertEqual(current((2026, 12, 31, 23, 59, 58), 2), (2027, 1, 1, 0, 0))
        self.assertEqual(current((2000, 2, 28, 23, 59, 59), 1), (2000, 2, 29, 0, 0))
        self.assertEqual(current((2100, 2, 28, 23, 59, 59), 1), (2100, 3, 1, 0, 0))
        self.assertEqual(current((2026, 10, 31, 0, 0, 0), 31 * 86400), (2026, 12, 1, 0, 0))
        self.assertEqual(clock["weekday"](2026, 12, 14), 0)
        self.assertIsNone(current((2026, 2, 29, 0, 0, 0), 0))
        self.assertIsNone(current(None, 0))
