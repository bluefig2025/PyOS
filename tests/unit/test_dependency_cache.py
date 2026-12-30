from tools.dependencies import obtain
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import os, hashlib, unittest


class CacheTests(unittest.TestCase):
    def test_checked_offline(self):
        with (
            TemporaryDirectory() as tmp,
            patch.dict(os.environ, OFFLINE="1"),
            patch("subprocess.run") as cmd,
        ):
            digest = hashlib.sha256(b"good").hexdigest()
            cache = Path(tmp)
            item = cache / (digest + "-file")
            lock = {
                "asset": dict(url="https://example.invalid/file", sha256=digest, profile="core")
            }
            self.assertFalse(obtain(lock, cache, "minimal", 1))
            with self.assertRaises(SystemExit):
                obtain(lock, cache, "core", 1)
            item.write_bytes(b"bad")
            with self.assertRaises(SystemExit):
                obtain(lock, cache, "core", 1)
            item.write_bytes(b"good")
            self.assertEqual(obtain(lock, cache, "full", 1)["asset"], item)
            cmd.assert_not_called()
