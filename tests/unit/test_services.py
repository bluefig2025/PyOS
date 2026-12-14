import unittest
from kernel.vfs import VFS, normalize
from kernel.scheduler import Scheduler
from kernel.logging import Logger
from kernel.memory import Budget
from drivers.keyboard import Keyboard
from userspace.pyshell import split, dispatch


class VFSTests(unittest.TestCase):
    def setUp(self):
        self.fs = VFS()
        self.fs.mkdir("/tmp")

    def test_normalization(self):
        self.assertEqual(normalize("../x/./a//..", "/tmp/q"), "/tmp/x")
        self.assertEqual(normalize("../../../"), "/")
        for invalid in ("", "a\x00b", "a" * 257):
            with self.assertRaises(ValueError):
                normalize(invalid)

    def test_file_lifecycle(self):
        f = self.fs
        f.chdir("/tmp")
        f.write("a", "hello")
        f.copy("a", "b")
        f.move("b", "c")
        self.assertEqual(f.listdir(), ["a", "c"])
        self.assertEqual(f.read("c"), "hello")
        self.assertEqual(f.stat("c")["size"], 5)
        f.remove("c")
        with self.assertRaises(OSError):
            f.read("c")

    def test_open(self):
        with self.fs.open("/tmp/a", "w") as f:
            self.assertEqual(f.write("abc"), 3)
        with self.assertRaises(ValueError):
            f.write("x")
        with self.fs.open("/tmp/a", "a") as f:
            f.write("def")
        with self.fs.open("/tmp/a") as f:
            self.assertEqual(f.read(2), "ab")
            self.assertEqual(f.read(), "cdef")
            with self.assertRaises(OSError):
                f.write("x")

    def test_virtual_files_are_live_and_protected(self):
        state = [1]
        self.fs.virtual("/tmp/live", lambda: str(state[0]))
        self.assertEqual(self.fs.read("/tmp/live"), "1")
        state[0] = 2
        self.assertEqual(self.fs.read("/tmp/live"), "2")
        for op in (lambda: self.fs.write("/tmp/live", "x"), lambda: self.fs.remove("/tmp/live"), lambda: self.fs.move("/tmp/live", "/tmp/new")):
            with self.assertRaises(OSError):
                op()
        self.assertFalse(self.fs.exists("/tmp/new"))

    def test_directory_errors(self):
        self.fs.write("/tmp/file", "x")
        for op in (lambda: self.fs.mkdir("/tmp"), lambda: self.fs.write("/missing/file", "x"), lambda: self.fs.read("/tmp"), lambda: self.fs.listdir("/tmp/file"), lambda: self.fs.remove("/tmp", True), lambda: self.fs.remove("/", True)):
            with self.assertRaises(OSError):
                op()

    def test_rename_self_and_cwd(self):
        self.fs.write("/tmp/a", "data")
        self.fs.move("/tmp/a", "/tmp/a")
        self.assertEqual(self.fs.read("/tmp/a"), "data")
        self.fs.mkdir("/tmp/sub")
        self.fs.chdir("/tmp/sub")
        with self.assertRaises(OSError):
            self.fs.remove(".", True)


class ShellTests(unittest.TestCase):
    def test_quotes_and_escaping(self):
        self.assertEqual(split('echo "hello world" \'\' x\\ y'), ["echo", "hello world", "", "x y"])

    def test_expansion(self):
        self.assertEqual(split('echo "$HOME" \'$HOME\' $?', {"HOME": "/home/user", "?": "7"}), ["echo", "/home/user", "$HOME", "7"])
        self.assertEqual(split('python -c "print(\'a\\nb\')"'), ["python", "-c", "print('a\\nb')"])

    def test_errors(self):
        for text in ("echo 'bad", "echo \\", "echo x > file", "a | b"):
            with self.assertRaises(ValueError):
                split(text)

    def test_dispatch(self):
        class Out:
            text = ""

            def write(self, text):
                self.text += text

        class Context:
            stdout = Out()
            commands = {"ok": lambda argv, c: len(argv)}

        c = Context()
        self.assertEqual(dispatch(["ok", "a", "b"], c), 2)
        self.assertEqual(dispatch(["missing"], c), 127)
        self.assertIn("unknown command", c.stdout.text)
        self.assertEqual(dispatch([], c), 0)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.s = Scheduler(lambda: self.now)

    def test_sleep_complete(self):
        runs = []

        def work():
            runs.append(1)
            yield 20
            runs.append(2)

        t = self.s.register("work", work())
        self.s.step()
        self.s.step()
        self.assertEqual(runs, [1])
        self.now = 20
        self.s.step()
        self.assertEqual(runs, [1, 2])
        self.assertEqual(t.state, "complete")

    def test_event_cancel_and_failure(self):
        def waiting():
            yield ("wait", "key")
            yield 0

        t = self.s.register("waiting", waiting())
        self.s.step()
        self.s.notify("other")
        self.assertEqual(t.state, "waiting")
        self.s.notify("key")
        self.s.step()
        self.assertEqual(t.runs, 2)
        self.assertTrue(self.s.cancel(t.id))
        self.assertFalse(self.s.cancel(t.id))

        def fail():
            yield -1

        bad = self.s.register("bad", fail())
        self.s.step()
        self.assertEqual(bad.state, "failed")
        self.assertIn("negative sleep", self.s.report())


class KeyboardTests(unittest.TestCase):
    def test_modifiers_and_release(self):
        k = Keyboard()
        self.assertEqual(k.feed(30), "a")
        k.feed(0x9e)
        self.assertNotIn(30, k.pressed)
        k.feed(42)
        self.assertEqual(k.feed(30), "A")
        self.assertEqual(k.feed(2), "!")
        k.feed(0xaa)
        k.feed(58)
        self.assertEqual(k.feed(30), "A")
        k.feed(29)
        self.assertEqual(k.feed(46), "\x03")

    def test_extended_and_special(self):
        k = Keyboard()
        k.feed(0xe0)
        self.assertEqual(k.feed(72), "UP")
        self.assertEqual(k.feed(28), "\n")
        self.assertEqual(k.feed(14), "\b")
        self.assertIsNone(k.feed(0xfa))


class PolicyTests(unittest.TestCase):
    def test_logging(self):
        out = []
        log = Logger(lambda: 42, out.append, 2)
        log.log("INFO", "a")
        log.log("ERROR", "b")
        log.log("DEBUG", "c")
        self.assertNotIn("INFO", log.read())
        self.assertEqual(len(out), 3)
        with self.assertRaises(ValueError):
            log.log("BAD", "x")

    def test_budget(self):
        b = Budget(100)
        b.reserve(90)
        with self.assertRaises(MemoryError):
            b.reserve(11)
        b.release(40)
        self.assertEqual(b.used, 50)
        with self.assertRaises(ValueError):
            b.release(60)


if __name__ == "__main__":
    unittest.main()
