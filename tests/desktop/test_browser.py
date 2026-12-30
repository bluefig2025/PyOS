"""Reader unit tests do not contact the network or need Qt."""

import tempfile
import unittest
from pathlib import Path
import sys
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runtime/apps"))
from browser_reader import START, MAX_PAGE, Reader, Redirects, address, read_page, web_url


class BrowserTests(unittest.TestCase):
    def test_addresses(self):
        fmt = "https://example.org/?q={query}"
        self.assertEqual(address("", fmt), START)
        self.assertEqual(address("example.org/test", fmt), "https://example.org/test")
        self.assertEqual(address("pyos & qt", fmt), "https://example.org/?q=pyos+%26+qt")
        self.assertEqual(address("pybrowser://history", fmt), "pybrowser://history")
        self.assertEqual(address("http://[::1]:8080/", fmt), "http://[::1]:8080/")

    def test_disallowed_urls(self):
        for url in (
            "file:///etc/passwd",
            "data:,data",
            "javascript:alert(1)",
            "http://u:p@example.com",
            "http://host:90000",
            "https://test/\nheader",
            "http://",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                web_url(url)
        with self.assertRaises(ValueError):
            Redirects().redirect_request(
                Request("https://example.org"), None, 302, "", {}, "http://example.org"
            )

    def test_html(self):
        title, out = Reader("https://example.org/docs/index").document(
            "<title>A &amp; B</title><h1>Read</h1><script>hidden</script>"
            '<style>hidden</style><a onclick="hidden" href="../next?a=b&amp;c=d">Go</a>'
            '<img src="file:///secret" alt="diagram"><a href="file:///etc/passwd">Local</a>'
            '<a href="javascript:alert(1)">Script</a>&lt;script&gt;'
        )
        self.assertEqual(title, "A & B")
        self.assertIn('href="https://example.org/next?a=b&amp;c=d"', out)
        self.assertIn("diagram", out)
        self.assertIn("&lt;script&gt;", out)
        for token in ("file:", "javascript:", "hidden", "<script", "<img"):
            self.assertNotIn(token, out)

    def test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "page.html"
            f.write_text("<title>Test</title>document")
            self.assertEqual(read_page(str(f), "test", True)[1], "Test")
            with self.assertRaises(ValueError):
                read_page(str(f), "test")
            f.write_bytes(b"x" * (MAX_PAGE + 1))
            with self.assertRaises(ValueError):
                read_page(str(f), "test", True)

    def test_complexity(self):
        with self.assertRaises(ValueError):
            Reader("https://example.org").document("<div>" * 80)


if __name__ == "__main__":
    unittest.main()
