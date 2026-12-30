"""Bounded HTTP reader for PyBrowser on PyOS. Only emit a small Qt HTML subset."""

from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
import stat
from urllib.parse import quote_plus, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_PAGE = 1024 * 1024
START = "pybrowser://start"
INTERNAL = (START, "pybrowser://history", "pybrowser://bookmarks", "pybrowser://settings")


def web_url(value):
    url = urlsplit(value)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or "\\" in value
        or " " in value
        or len(value) > 4096
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Use a valid HTTP or HTTPS address")
    if url.port == 0:
        raise ValueError("Invalid port")
    return value


def address(text, search):
    text = text.strip()
    if not text or text == "about:blank":
        return START
    if text in INTERNAL:
        return text
    if " " not in text:
        if re.match(r"^(localhost|[\w.-]+\.[\w-]+|\[[0-9a-fA-F:]+\])(:\d+)?([/?#]|$)", text):
            return web_url("https://" + text)
        if re.match(r"^[a-zA-Z][\w+.-]*:", text):
            return web_url(text)
    return web_url(search.format(query=quote_plus(text)))


class Redirects(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        web_url(newurl)
        if req.type == "https" and urlsplit(newurl).scheme != "https":
            raise ValueError("Refused a redirect from HTTPS to HTTP")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Reader(HTMLParser):
    tags = set(
        "p h1 h2 h3 h4 h5 h6 div blockquote pre code b i em strong ul ol li a u small sup sub dl dt dd".split()
    )
    hidden = {"script", "style", "template", "svg", "iframe", "object", "canvas"}

    def __init__(self, url):
        super().__init__()
        self.url = url
        self.parts = []
        self.title = []
        self.skip = None
        self.stack = []
        self.link_size = 0

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in self.hidden or tag == "title":
            self.skip = tag
            return
        if len(self.parts) > 24000 or len(self.stack) > 64:
            raise ValueError("Page too complex for reader mode")
        if tag in ("br", "hr"):
            self.parts.append("<" + tag + ">")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self.parts.append(escape(alt[:200]))
        elif tag in self.tags:
            attr = ""
            if tag == "a":
                value = dict(attrs).get("href") or ""
                try:
                    dest = web_url(urljoin(self.url, value)) if value else ""
                    if dest:
                        self.link_size += len(dest)
                        attr = ' href="' + escape(dest) + '"'
                except ValueError:
                    pass
            if self.link_size > MAX_PAGE:
                raise ValueError("Too many links for reader mode")
            self.stack.append(tag)
            self.parts.append("<" + tag + attr + ">")

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip:
                self.skip = None
        elif tag in self.stack:
            while self.stack:
                name = self.stack.pop()
                self.parts.append("</" + name + ">")
                if name == tag:
                    break

    def handle_data(self, data):
        if self.skip == "title":
            self.title.append(data)
        elif not self.skip:
            self.parts.append(escape(data))

    def document(self, text):
        self.feed(text)
        self.close()
        title = " ".join("".join(self.title).split())[:160]
        return title or urlsplit(self.url).hostname or "Document", "".join(self.parts)


def read_page(url, agent, local=False):
    if local:
        path = Path(url)
        if path.suffix.lower() not in (".htm", ".html") or not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("Select a regular HTML file in PyFiles")
        with path.open("rb") as stream:
            raw = stream.read(MAX_PAGE + 1)
        charset = "utf-8"
        plain = False
    else:
        request = Request(
            web_url(url),
            headers={
                "User-Agent": agent,
                "Accept": "text/html,text/plain,application/xhtml+xml",
                "Accept-Encoding": "identity",
            },
        )
        with build_opener(ProxyHandler({}), Redirects()).open(request, timeout=10) as response:
            url = web_url(response.geturl())
            kind = response.headers.get_content_type()
            if kind not in ("text/html", "text/plain", "application/xhtml+xml"):
                raise ValueError("Reader mode cannot display " + kind)
            plain = kind == "text/plain"
            charset = (response.headers.get_content_charset() or "utf-8").lower()
            if charset not in ("utf-8", "utf8", "iso-8859-1", "windows-1252", "ascii", "us-ascii"):
                charset = "utf-8"
            raw = response.read(MAX_PAGE + 1)
    if len(raw) > MAX_PAGE:
        raise ValueError("Page exceeds the 1 MiB reader limit")
    text = raw.decode(charset, errors="replace")
    if plain:
        return url, urlsplit(url).hostname, "<pre>" + escape(text) + "</pre>"
    title, html = Reader(url).document(text)
    if "<h1>" not in html:
        html = "<h1>" + escape(title) + "</h1>" + html
    return url, title, html
