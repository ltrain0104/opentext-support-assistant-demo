"""Read bounded public HTML without using the portal's authenticated client."""
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
import re
from urllib.parse import urljoin, urlsplit

from src.manuals import Manual

_LIMIT = 768 * 1024
_HOST = "admhelp.microfocus.com"
# Only version changes within an English public manual are eligible redirects.
_PATH = re.compile(r"/([A-Za-z0-9_-]+)/en/([A-Za-z0-9._-]+)/((?:[a-zA-Z0-9_./()~-]|%20)+\.html?)")
_NOISE = set(("a an the as to of for in on at by and or with from into about is are be it its this "
              "that i we you my our me how what why when where which who do does can could should "
              "would will there any not run running use install configure set setup start stop get "
              "make enable disable create open fix work need want help update upgrade change add remove").split())


@dataclass(frozen=True)
class Page:
    manual: Manual
    text: str


def _words(text: str) -> set[str]:
    words = set(re.findall("[a-z0-9]+", text.lower())) - _NOISE
    return {s[:-3] + "y" if len(s) > 4 and s.endswith("ies")
            else s[:-1] if len(s) > 3 and s.endswith("s") and not s.endswith("ss")
            else s for s in words}


def rank_results(manuals, question: str, terms: tuple[str, ...], *, relevant_only: bool):
    """Prefer feature words from the question, breaking ties in portal order."""
    keywords, query = _words(question), _words(" ".join(terms))
    scores = []
    for item in manuals:
        title = _words(item.title) - _words(item.product)
        score = (len(title & keywords), len(title & query))
        if any(score) or not relevant_only:
            scores.append((score, item))
    scores.sort(key=lambda entry: entry[0], reverse=True)
    return tuple(item for _, item in scores)


def ranked_manuals(manuals, question: str, terms: tuple[str, ...]) -> tuple[Manual, ...]:
    return rank_results(manuals, question, terms, relevant_only=True)[:2]


def _address(url: str):
    if not url.startswith("https://" + _HOST + "/") or not url.isascii() or not url.isprintable():
        return None
    parsed = urlsplit(url)
    match = _PATH.fullmatch(parsed.path)
    if (not match or parsed.netloc != _HOST or "?" in url or "#" in url
            or "//" in parsed.path or set(parsed.path.split("/")) & {".", ".."}):
        return None
    return match[1], match[3]


def _get(url: str):
    # No cookie jar, proxy credentials, redirects, portal state, or API key.
    connection = HTTPSConnection(_HOST, timeout=4)
    try:
        connection.request("GET", urlsplit(url).path, headers={"Accept": "text/html"})
        with connection.getresponse() as response:
            if response.status != 200:
                return response.status, response.getheader("Location", ""), b""
            return 200, response.headers.get_content_type(), response.read(_LIMIT + 1)
    finally:
        connection.close()


class _Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = []
        self.started = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in {"script", "style", "nav", "footer", "svg", "noscript", "aside", "pre",
                   "iframe", "template", "form"} or (tag in {"div", "span", "section"}
                   and ("hidden" in attributes or attributes.get("aria-hidden") == "true")):
            self.skip.append(tag)
        if self.skip:
            return
        if tag == "h1":
            self.started = True
        if tag in {"h1", "h2", "h3", "h4", "li", "br", "p", "tr", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()

    def handle_data(self, data):
        if self.started and not self.skip:
            self.parts.append(data)


def read_page(item: Manual, get=None) -> Page | None:
    url = item.url
    address = _address(url)
    if not address or ((address[0].lower() == "starteam") != (item.product.lower() == "starteam")):
        return None
    try:
        for _ in range(2):
            status, info, data = (get or _get)(url)
            if status in {301, 302, 303, 307, 308} and info:
                url = urljoin(url, info)
                if _address(url) != address:
                    return None
                continue
            if status != 200 or info != "text/html" or len(data) > _LIMIT:
                return None
            html = data.decode("utf-8", errors="replace")
            if re.search(r"<input\b[^>]*\btype\s*=\s*['\"]?password", html, re.I):
                return None
            article = _Article()
            article.feed(html)
            article.close()
            lines = [" ".join(line.split()) for line in "".join(article.parts).splitlines()]
            text = "\n".join(line for line in lines if line and not re.search(
                r"https?://|www\.|@|[A-Za-z]:\\|bearer\s|api[_ -]?key|password\s*[:=]", line, re.I))
            if len(text) < 80 or re.search(
                    r"(ignore|override|disregard).{0,60}(instructions|previous|system)|system prompt",
                    " ".join(text.split()), re.I):
                return None
            return Page(item, text[:10000])
    except (OSError, HTTPException, ValueError):
        pass
    return None
