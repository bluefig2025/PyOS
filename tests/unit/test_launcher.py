"""Check the QEMU launch arguments without starting a VM."""
import os
import sys
import unittest
from unittest.mock import patch

from tools import run


class LauncherTests(unittest.TestCase):
    def launch(self, *options, env=None):
        with (
            patch.dict(os.environ, {"OVMF_CODE": __file__}, clear=True),
            patch.object(sys, "argv", ["run.py", *options]),
            patch.object(run, "vars_copy", return_value="vars.fd"),
            patch.object(run.subprocess, "call", return_value=0) as start,
            patch("builtins.print"),
        ):
            if env is not None:
                os.environ["NETWORK"] = env
            with self.assertRaises(SystemExit) as exit_status:
                run.main()
            self.assertEqual(exit_status.exception.code, 0)
            return start.call_args.args[0]

    def test_default_and_explicit_network(self):
        for args, env in [((), None), ((), ""), (("--network",), "0"), ((), "1")]:
            with self.subTest(args=args, env=env):
                argv = self.launch(*args, env=env)
                self.assertEqual(argv.count("user,id=n"), 1)
                self.assertIn("virtio-net-pci,disable-legacy=on,netdev=n", argv)
                self.assertNotIn("-net", argv)

    def test_offline(self):
        for args, env in [(("--offline",), None), (("--offline",), "1"), ((), "0")]:
            with self.subTest(args=args, env=env):
                argv = self.launch(*args, env=env)
                self.assertEqual(argv[argv.index("-net") + 1], "none")
                self.assertNotIn("-netdev", argv)
