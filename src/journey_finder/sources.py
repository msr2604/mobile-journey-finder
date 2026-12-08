"""Checking what research cites. A model that reads the web will sometimes cite a page that
does not say what it claims, so every source comes with the exact words that support the
journey, and code (not a model) opens the page and looks for those words.

The check answers one narrow question per cited page: does it load, and is the quote on it?

- found:       the page loads and the quote (three words or more) is in the text a reader
               sees: not in a comment, a script, a template or an element the page hides
- not_found:   the page loads; the quote is not there (or is too short, or none was given)
- unreachable: the page could not be read (down, too slow, not a web page, robots.txt)
- blocked:     the page is on a host research never reads (code hosts, app download
               sites, the app's own source hosts) or is a copy of a page there, so it was
               not opened

"Found" says the words are on the page. It does not say the page is right, or that the
words mean what the journey says.

It is deliberately conservative about where it goes: http(s) only, public hosts only (no
local, private or carrier-shared addresses), robots.txt respected, a size cap, a timeout
for each wait and one for the page as a whole. Redirects are followed by hand, a few at
most, and every hop is held to the same rules, robots.txt included, before anything is
sent to it: a public page that redirects to a private address is never asked for. Pages
are fetched once and their text kept for audit.
"""

import hashlib
import html
import importlib
import importlib.util
import ipaddress
import logging
import re
import socket
import ssl
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from journey_core.book import Book, Checked

from journey_finder import __version__
from journey_finder.prompts import BLOCKED_DOMAINS

log = logging.getLogger(__name__)

USER_AGENT = f"journey-finder/{__version__} (source check)"
TIMEOUT_S = 15              # one wait for the server to answer or send more
PAGE_SECONDS = 45           # all of one page: robots.txt, redirects, headers and content
MAX_BYTES = 2_000_000
MAX_HOPS = 5                # redirects followed for one page
REDIRECTS = (301, 302, 303, 307, 308)
# elements whose content is not the page's text
HIDDEN = ("script", "style", "noscript", "template")
# elements with no content and no end tag: one that is hidden hides nothing after it
VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                  "param", "source", "track", "wbr"))
MIN_QUOTE_WORDS = 3         # a shorter quote is never "found": two words are on any page
SHINGLE = 4                 # words per piece when a quote is matched loosely
LOOSE_SHARE = 0.8           # share of a quote's pieces that must be on the page
PASSAGE_CHARS = 600         # most page text shown back for a quote that was not found
PASSAGE_CONTEXT = 15        # words of context either side of the closest match
ACTOR = "source-check"

Fetch = Callable[[str], str | None]      # page text, or None when it cannot be read

_TAG_NAME = re.compile(r"[a-z][a-z0-9]*")
_ATTR_VALUE = re.compile(r"=\s*(?:\"[^\"]*\"|'[^']*')")
_HIDDEN_ATTR = re.compile(r"\shidden(?=[\s=/>])")
_HIDDEN_STYLE = re.compile(r"\sstyle\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|"
                           r"visibility\s*:\s*hidden)")
_NOT_WORD = re.compile(r"[^\w]+")
_WORD = re.compile(r"\w+")
_robots: dict[str, RobotFileParser] = {}
NOTHING_ALLOWED = ["User-agent: *", "Disallow: /"]


def quote_on_page(quote: str, text: str) -> bool:
    """The quote is on the page: its words in order, as whole words (ignoring case, spacing
    and punctuation), or with most of its word runs present (pages reflow, add links and
    smart quotes). A quote of one or two words is on almost any page, so it is never
    counted as found."""
    want, have = _words(quote), _words(text)
    if len(want) < MIN_QUOTE_WORDS:
        return False
    if f" {' '.join(want)} " in f" {' '.join(have)} ":      # "log in" is not in "blog in"
        return True
    if len(want) < SHINGLE:
        return False
    page = {tuple(have[i:i + SHINGLE]) for i in range(len(have) - SHINGLE + 1)}
    pieces = [tuple(want[i:i + SHINGLE]) for i in range(len(want) - SHINGLE + 1)]
    return sum(1 for p in pieces if p in page) >= LOOSE_SHARE * len(pieces)


def nearest_passage(quote: str, text: str, limit: int = PASSAGE_CHARS) -> str:
    """The part of the page that comes closest to `quote`: the run of words as long as the
    quote that shares most words with it, with a little context either side, in the page's
    own words (spacing tidied), at most `limit` characters. With nothing in common, the
    start of the page. One pass over the page, however long it is."""
    spots = list(_WORD.finditer(text))
    if not spots:
        return ""
    want = _words(quote)
    wanted = set(want)
    size = min(max(len(want), 1), len(spots))
    hits = [m.group().lower() in wanted for m in spots]
    score = best = sum(hits[:size])
    start = 0
    for i in range(1, len(spots) - size + 1):
        score += hits[i + size - 1] - hits[i - 1]
        if score > best:
            best, start = score, i
    first = spots[max(0, start - PASSAGE_CONTEXT) if best else 0].start()
    last = spots[min(len(spots) - 1, start + size - 1 + PASSAGE_CONTEXT)].end()
    passage = " ".join(text[first:last].split())
    if len(passage) <= limit:
        return passage
    return passage[:limit].rsplit(" ", 1)[0] + " ..."


def page_text(markup: str) -> str:
    """The text a reader of the page sees: tags dropped; comments, scripts, styles and
    templates dropped with their content, and so is an element the page itself hides (the
    `hidden` attribute, or `display:none` / `visibility:hidden` in its own `style`). What a
    stylesheet or a script hides is not known and stays. One pass over the page, however
    it is written: a page full of unclosed tags costs no more than a tidy one."""
    out: list[str] = []
    lower = markup.lower()
    i, n = 0, len(markup)
    while i < n:
        start = markup.find("<", i)
        if start < 0:
            out.append(markup[i:])
            break
        out.append(markup[i:start])
        if lower.startswith("<!--", start):
            end = lower.find("-->", start + 4)
            if end < 0:
                break                        # never closed: nothing after it is text
            out.append(" ")
            i = end + 3
            continue
        end = markup.find(">", start + 1)
        if end < 0:                          # a "<" that opens no tag: the rest is text
            out.append(markup[start:])
            break
        out.append(" ")
        i = end + 1
        name = _TAG_NAME.match(lower, start + 1)
        if name is None:
            continue
        if name.group() in HIDDEN:
            close = lower.find("</" + name.group(), i)
            if close < 0:
                break                        # never closed: nothing after it is text
            end = markup.find(">", close)
            i = n if end < 0 else end + 1
        elif name.group() not in VOID and _hides(lower[start:end + 1]):
            i = _after_element(lower, name.group(), i)
    return html.unescape("".join(out))


def _hides(tag: str) -> bool:
    """A start tag (lower case) that hides its element: `hidden`, or `display:none` /
    `visibility:hidden` in its `style`."""
    if tag.endswith("/>"):
        return False
    bare = _ATTR_VALUE.sub("=", tag)         # `class="a hidden b"` is not the attribute
    return _HIDDEN_ATTR.search(bare) is not None or _HIDDEN_STYLE.search(tag) is not None


def _after_element(lower: str, name: str, start: int) -> int:
    """Where the element `name`, whose start tag ends at `start`, is closed: past its end
    tag, counting elements of the same name inside it. The end of the page if never."""
    depth = 1
    for tag in re.compile(rf"<(/?){name}(?![a-z0-9])").finditer(lower, start):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            end = lower.find(">", tag.end())
            return len(lower) if end < 0 else end + 1
    return len(lower)


def _words(text: str) -> list[str]:
    return [w for w in _NOT_WORD.split(text.lower()) if w]


class SourceChecker:
    def __init__(self, fetch: Fetch | None = None, cache_dir: Path | None = None,
                 workers: int = 6) -> None:
        self._fetch = fetch or fetch_public_page
        self._cache_dir = cache_dir
        self._workers = workers
        self._pages: dict[str, str | None] = {}

    def check(self, book: Book, blocked: tuple[str, ...] = ()) -> int:
        """Check every cited page not checked yet. Returns how many were checked.

        A page on a host research never reads (BLOCKED_DOMAINS, and `blocked`: the app's own
        source hosts) is not opened at all; its evidence is marked blocked."""
        hosts = (*BLOCKED_DOMAINS, *blocked)
        todo = {e.source for j in book.journeys for e in j.evidence
                if e.source and e.checked is Checked.NOT_CHECKED}
        fresh = [url for url in todo if url not in self._pages and not on_host(url, hosts)]
        if fresh:
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                for url, text in zip(fresh, pool.map(self._load, fresh), strict=True):
                    self._pages[url] = text
        for journey in book.journeys:
            # by page and quote: two quotes from one page can have different verdicts
            results = {(e.source, e.quote): self._verdict(e.quote, self._pages.get(e.source),
                                                          on_host(e.source, hosts))
                       for e in journey.evidence
                       if e.source in todo and e.checked is Checked.NOT_CHECKED}
            if results:
                book.set_checks(journey.id, results, ACTOR)
        return len(todo)

    def page(self, url: str) -> str | None:
        """The text of a page this checker already read (None when it was not read or could
        not be). Never fetches: the quote repair works from what the check saw."""
        return self._pages.get(url)

    @staticmethod
    def _verdict(quote: str, text: str | None, blocked: bool = False) -> Checked:
        if blocked:
            return Checked.BLOCKED
        if text is None:
            return Checked.UNREACHABLE
        return Checked.FOUND if quote_on_page(quote, text) else Checked.NOT_FOUND

    def _load(self, url: str) -> str | None:
        """The page's text: from the kept copy, else read now, within PAGE_SECONDS in all.
        A copy that cannot be read or written is done without: the page is read again."""
        cached = self._cache_file(url)
        try:
            if cached is not None and cached.is_file():
                return cached.read_text(encoding="utf-8")
        except (OSError, ValueError) as err:
            log.debug("source check could not read its copy of %s: %s", url, err)
        text = _in_time(self._fetch, url, PAGE_SECONDS)
        try:
            if text is not None and cached is not None:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_text(text, encoding="utf-8")
        except OSError as err:
            log.debug("source check could not keep a copy of %s: %s", url, err)
        return text

    def _cache_file(self, url: str) -> Path | None:
        if self._cache_dir is None:
            return None
        name = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:20]
        return self._cache_dir / f"{name}.txt"


# ---- fetching -------------------------------------------------------------------------

def _in_time(fetch: Fetch, url: str, seconds: float) -> str | None:
    """What `fetch(url)` gives, or None when it fails or has not answered after `seconds`.
    Each wait on the network has its own timeout, but a server that sends a little at a
    time passes every one of them; the clock here is for the page as a whole. A read that
    slow is left behind in a thread of its own, which ends with the program."""
    answer: list[str | None] = []

    def read() -> None:
        try:
            answer.append(fetch(url))
        except Exception as err:
            log.debug("source check could not read %s: %s", url, err)

    thread = threading.Thread(target=read, name="journey-source-check", daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        log.debug("source check gave up on %s after %g s", url, seconds)
    return answer[0] if answer else None


def on_host(url: str, hosts: tuple[str, ...]) -> bool:
    """`url` is on one of `hosts` or a subdomain of one (`raw.githubusercontent.com` is on
    `githubusercontent.com`), or is a copy of a page there: an address that names one of
    them in its path (`web.archive.org/web/2026/https://github.com/acme/app`)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    # a query that names a host (`?ref=github.com`) is no copy; a path written escaped
    # (`/https%3A%2F%2Fgithub.com/...`) is read as it would be served
    rest = unquote(unquote(parts.path)).lower()
    return any(host == h or host.endswith("." + h) or _written(h).search(rest)
               for h in (x.lower() for x in hosts) if h)


@cache
def _written(host: str) -> re.Pattern[str]:
    """`host` written out inside an address, as a whole name and not part of a longer one."""
    return re.compile(rf"(?<![\w-]){re.escape(host)}(?![\w-]|\.\w)")


def is_public_host(host: str) -> bool:
    """True when every address `host` resolves to is on the public internet."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(_public(str(info[4][0])) for info in infos)


def _public(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text.split("%", maxsplit=1)[0])     # no IPv6 zone
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    # is_global is False for private, loopback, link-local, reserved and carrier-shared
    # (100.64.0.0/10) addresses alike
    return address.is_global and not address.is_multicast


@cache
def _tls() -> ssl.SSLContext:
    """Certificate checking that works where Python ships without a certificate store (the
    python.org build on macOS): the system store, else certifi, else the OS bundle."""
    context = ssl.create_default_context()
    if context.cert_store_stats()["x509_ca"]:
        return context
    if importlib.util.find_spec("certifi") is not None:
        return ssl.create_default_context(cafile=importlib.import_module("certifi").where())
    bundle = Path("/etc/ssl/cert.pem")
    return ssl.create_default_context(cafile=str(bundle)) if bundle.is_file() else context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are not followed for us: each hop is checked first (`_open`)."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


@cache
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect,
                                       urllib.request.HTTPSHandler(context=_tls()))


def _may_read(url: str) -> bool:
    parts = urlsplit(url)
    # a redirect to a code host is not followed either
    return (parts.scheme in ("http", "https") and bool(parts.hostname)
            and not on_host(url, BLOCKED_DOMAINS) and is_public_host(parts.hostname or ""))


def _open(url: str, send: Callable[[urllib.request.Request], "urllib.request._UrlopenRet"]
          | None = None, robots: Callable[[str], bool] | None = None,
          ) -> "urllib.request._UrlopenRet":
    """Open `url`, following at most MAX_HOPS redirects. Every address, the first and each
    one a redirect names, must be a public web address, and one `robots` allows (when
    given), before a request goes to it."""
    send = send or (lambda request: _opener().open(request, timeout=TIMEOUT_S))
    for _ in range(MAX_HOPS + 1):
        if not _may_read(url):
            raise ValueError("not a public web address")
        if robots is not None and not robots(url):
            raise ValueError("its site's robots.txt does not allow it")
        request = urllib.request.Request(url, headers={   # noqa: S310
            "User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"})
        try:
            return send(request)
        except urllib.error.HTTPError as err:
            target = err.headers.get("Location") if err.code in REDIRECTS else None
            err.close()
            if not target:
                raise
            url = urljoin(url, target)
    raise ValueError("too many redirects")


def _allowed_by_robots(url: str) -> bool:
    """May `url` be read, going by its site's robots.txt? Yes when the file allows it, or
    the site has none (404 and the like). No when the file forbids it, when the site
    refuses to show the file (401, 403), and when the file cannot be read (a server error,
    no answer): what the site wants is then not known, so nothing is read."""
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in _robots:
        parser = RobotFileParser()
        try:
            with _open(root + "/robots.txt") as response:
                lines = response.read(MAX_BYTES).decode("utf-8", errors="replace").splitlines()
            parser.parse(lines)
        except urllib.error.HTTPError as err:
            refused = err.code in (401, 403) or err.code >= 500
            parser.parse(NOTHING_ALLOWED if refused else [])
        except (urllib.error.URLError, OSError, ValueError):
            parser.parse(NOTHING_ALLOWED)
        _robots[root] = parser
    return _robots[root].can_fetch(USER_AGENT, url)


def fetch_public_page(url: str) -> str | None:
    """The text of a public web page, or None when it must not or cannot be read. The
    first address and every one a redirect names are held to the same rules, robots.txt
    included."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    try:
        with _open(url, robots=_allowed_by_robots) as response:
            kind = response.headers.get_content_type()
            if not (kind.startswith("text/") or kind.endswith(("json", "xml"))):
                return None
            raw = response.read(MAX_BYTES)
            charset = response.headers.get_content_charset() or "utf-8"
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return page_text(raw.decode(charset, errors="replace"))
