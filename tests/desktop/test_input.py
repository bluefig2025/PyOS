import unittest
from pyinput import Mouse, Input, Event


class InputTests(unittest.TestCase):
    def test_signed_motion_and_buttons(self):
        m = Mouse(100, 100)
        for b in (0x1F, 250):
            self.assertEqual(m.feed(b, 0), [])
        events = m.feed(4, 0)
        self.assertEqual((m.x, m.y, m.buttons), (44, 46, 7))
        self.assertEqual([e.button for e in events], [0, 1, 2, 4])
        m.feed(8, 10)
        m.feed(0, 10)
        self.assertEqual([e.kind for e in m.feed(0, 10)], ["MOUSE_UP"] * 3)

    def test_overflow_clamp_resync(self):
        m = Mouse(100, 100)
        for b in [0, 0xC8, 99, 99]:
            m.feed(b, 0)
        self.assertEqual(m.errors, 2)
        self.assertEqual(m.x, 50)
        m.feed(8, 20)
        for b in [8, 110, 120]:
            m.feed(b, 300)
        self.assertEqual((m.x, m.y), (99, 0))

    def test_mixed(self):
        q = Input(100, 100)
        result = []
        for b in (264, 42, 266, 30, 256, 158, 170):
            result.extend(q.decode(b, 40))
        self.assertEqual(result[2].text, "A")
        self.assertEqual(result[3].kind, "MOUSE_MOVE")
        self.assertEqual(result[-1].kind, "KEY_UP")
        self.assertFalse(q.keys.pressed)

    def test_click_time_target_distance(self):
        q = Input(30, 30)
        for t, x, name, expected in [
            (0, 1, "x", False),
            (420, 2, "x", True),
            (900, 2, "x", False),
            (1400, 3, "x", False),
            (1450, 4, "y", False),
            (1500, 20, "y", False),
        ]:
            e = Event("CLICK", t, x, 0)
            q.clicked(e, name)
            self.assertEqual(e.double, expected)
