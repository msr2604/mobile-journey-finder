"""Checking what research cites. A model that reads the web will sometimes cite a page that
does not say what it claims, so every source comes with the exact words that support the
journey, and code (not a model) opens the page and looks for those words.

The check answers one narrow question per cited page: does it load, and is the quote on it?

- found:       the page loads and the quote (three words or more) is in the text a reader
               sees: not in a comment, a script, a template or an element the page hides
- not_found:   the page loads; the quote is not there (or is too short, or none was given)
- unreachable: the page could not be read (down, too slow, not a web page, robots.txt),
               or it had almost no text (a page built by JavaScript): not knowing what
               it says is not the same as the quote missing from it
- blocked:     the page is on a host research never reads (code hosts, app download
               sites, the app's own source hosts) or is a copy of a page there, so it was
               not opened

"Found" says the words are on the page. It does not say the page is right, or that the
words mean what the journey says.

It is deliberately conservative about where it goes: http(s) only, public hosts only (no
local, private or carrier-shared addresses), robots.txt respected, a size cap, a timeout
for each wait and one for the page as a whole. Redirects are followed by hand, a few at
most, and every hop is held to the same rules, robots.txt included, before anything is
sent to it: a public page that redirects to a private address is never asked for. A host
is looked up once, and the connection goes to the address that was checked, so a name
that answers "public" to the check and "private" a moment later reaches nothing private.
(So proxies set in the environment are not used.) Pages are fetched once and their text
kept for audit.
"""

import bisect
import hashlib
import html
import http.client
import importlib
import importlib.util
import ipaddress
import logging
import os
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import cache, partial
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
# elements inside a line of text: their tags join, so `<b>believ</b>able` stays one word
INLINE = frozenset(("a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "font",
                    "i", "kbd", "mark", "q", "s", "samp", "small", "span", "strong", "sub",
                    "sup", "time", "u", "var"))
CACHE_DAYS = 7              # a kept copy of a page older than this is read again
TRIES = 2                       # reads of a page that could not be read, in one run
CUT = "\n[journey-finder: the page was longer than 2 MB; the rest was not read]"
# elements with no content and no end tag: one that is hidden hides nothing after it
VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                  "param", "source", "track", "wbr"))
MIN_QUOTE_WORDS = 3         # a shorter quote is never "found": two words are on any page
MIN_QUOTE_CHARS = 8         # the same for Chinese and Japanese, counted in characters
MIN_PAGE_WORDS = 12         # a page with less text was not really read (built by a script)
SHINGLE = 4                 # words per piece when a quote is matched loosely
LOOSE_SHARE = 0.8           # share of a quote's pieces that must be on the page
LOOSE_SLACK = 3             # words a loose match may gain or lose on the way
MAX_SPOTS = 100             # places on one page a run of four words is looked at
MAX_TAG = 8192              # characters of one tag read with quotes in mind
# words that turn a sentence around: a loose match must keep every one of them (and
# every number) as the page has them. "t" is what is left of "n't" ("isn't")
NEGATIONS = frozenset(("not", "no", "never", "nor", "none", "nothing", "nobody", "neither",
                       "cannot", "without", "t"))
PASSAGE_CHARS = 600         # most page text shown back for a quote that was not found
PASSAGE_CONTEXT = 15        # words of context either side of the closest match
ACTOR = "source-check"

Fetch = Callable[[str], str | None]      # page text, or None when it cannot be read

# a custom element's name has a hyphen (`<style-guide>`): it is not the element `style`
_TAG_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]*)*")
# a page that names its charset in a <meta> tag only (`<meta charset="windows-1252">`)
_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([a-z0-9_.:-]+)""", re.I)
# not part of what a reader sees: a soft hyphen, zero-width spaces and joiners
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
_ATTR_VALUE = re.compile(r"=\s*(?:\"[^\"]*\"|'[^']*')")
_HIDDEN_ATTR = re.compile(r"\shidden(?=[\s=/>])")
_HIDDEN_STYLE = re.compile(r"\sstyle\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|"
                           r"visibility\s*:\s*hidden)")
_NOT_WORD = re.compile(r"[^\w]+")
# scripts written without spaces between words: each character counts as a word
_NO_SPACES = re.compile(r"([\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])")
_TAG_END = re.compile(r"""(?:[^"'>]|"[^"]*"|'[^']*')*>""")
_WORD = re.compile(r"\w+")
_robots: dict[str, RobotFileParser] = {}
_robots_lock = threading.Lock()
_robots_reading: dict[str, threading.Lock] = {}     # one read of a site's robots.txt at a time
NOTHING_ALLOWED = ["User-agent: *", "Disallow: /"]


def quote_on_page(quote: str, text: str) -> bool:
    """The quote is on the page: its words in order, as whole words (ignoring case, spacing
    and punctuation), or loosely: most of its runs of four words in one place on the page
    (pages reflow, add links and smart quotes), with the same "not"s and numbers as the
    page has there, so a quote that adds or drops a "not", or stitches two places
    together, is not found. A quote of one or two words is on almost any page, so it is
    never counted as found."""
    want, have = _words(quote), _words(text)
    if len(want) < MIN_QUOTE_WORDS or (_NO_SPACES.search(quote)
                                       and len(want) < MIN_QUOTE_CHARS):
        return False
    if f" {' '.join(want)} " in f" {' '.join(have)} ":      # "log in" is not in "blog in"
        return True
    if len(want) < SHINGLE:
        return False
    return _loosely_on_page(want, have)


def _loosely_on_page(want: list[str], have: list[str]) -> bool:
    where: dict[tuple[str, ...], list[int]] = {}
    for i in range(len(have) - SHINGLE + 1):
        where.setdefault(tuple(have[i:i + SHINGLE]), []).append(i)
    pieces = [tuple(want[k:k + SHINGLE]) for k in range(len(want) - SHINGLE + 1)]
    # each piece found at page position p sits at offset p - k from the quote's start;
    # a quote in one place has its pieces at nearly one offset
    hits = sorted((p - k, k, p) for k, piece in enumerate(pieces)
                  for p in where.get(piece, ())[:MAX_SPOTS])
    offsets = [h[0] for h in hits]
    need = LOOSE_SHARE * len(pieces)
    for offset in sorted(set(offsets)):
        lo = bisect.bisect_left(offsets, offset - LOOSE_SLACK)
        hi = bisect.bisect_right(offsets, offset + LOOSE_SLACK)
        near = {k for _, k, _ in hits[lo:hi]}
        if len(near) < need:
            continue
        # the stretch of page the whole quote sits on, its unmatched ends included
        first = max(0, offsets[lo])
        last = offsets[hi - 1] + len(want)
        if _turning(want) == _turning(have[first:last]):    # no "not" added or lost
            return True
    return False


def _turning(words: list[str]) -> tuple[int, list[str]]:
    """How many words turn the sentence around ("no" may be "without" on the page), and
    the numbers, in order."""
    return sum(w in NEGATIONS for w in words), [w for w in words if w.isdigit()]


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
        name = _TAG_NAME.match(lower, start + 1)
        whole = (_TAG_END.match(markup, start + 1, min(n, start + 1 + MAX_TAG))
                 if name is not None else None)
        # a ">" inside a quoted attribute value (`title="a>b"`) does not end the tag
        end = whole.end() - 1 if whole is not None else markup.find(">", start + 1)
        if end < 0:                          # a "<" that opens no tag: the rest is text
            out.append(markup[start:])
            break
        closing = _TAG_NAME.match(lower, start + 2) if lower.startswith("</", start) else None
        tag = (name or closing)
        out.append("" if tag is not None and tag.group() in INLINE else " ")
        i = end + 1
        if name is None:
            continue
        if name.group() in HIDDEN:
            shut = re.compile(rf"</{name.group()}(?![a-z0-9-])").search(lower, i)
            if shut is None:
                break                        # never closed: nothing after it is text
            end = markup.find(">", shut.start())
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
    for tag in re.compile(rf"<(/?){name}(?![a-z0-9-])").finditer(lower, start):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            end = lower.find(">", tag.end())
            return len(lower) if end < 0 else end + 1
    return len(lower)


def _meta_charset(raw: bytes) -> str:
    """The charset a page names in a <meta> tag near its top, else UTF-8."""
    named = _META_CHARSET.search(raw[:4096])
    return named.group(1).decode("ascii", "replace") if named else "utf-8"


def _words(text: str) -> list[str]:
    """The words of `text`, lower case. Letters are compared in one form (NFKC), so an
    accented letter written as one character or as a letter and an accent is the same,
    and a soft hyphen or a zero-width space inside a word does not split it."""
    text = unicodedata.normalize("NFKC", text.translate(_INVISIBLE)).lower()
    return [w for w in _NOT_WORD.split(_NO_SPACES.sub(r" \1 ", text)) if w]


class SourceChecker:
    def __init__(self, fetch: Fetch | None = None, cache_dir: Path | None = None,
                 workers: int = 6) -> None:
        self._fetch = fetch
        self._blocked: tuple[str, ...] = ()      # the app's own source hosts, from check()
        self._cache_dir = cache_dir
        self._workers = workers
        self._pages: dict[str, str | None] = {}
        self._tries: dict[str, int] = {}         # how often each page that failed was tried

    def check(self, book: Book, blocked: tuple[str, ...] = ()) -> int:
        """Check every cited page not checked yet, and try again a page that could not be
        read (down for a moment), up to TRIES times in all in this checker's life: one in
        each later round, and again in a later run. Returns how many were checked.

        A page on a host research never reads (BLOCKED_DOMAINS, and `blocked`: the app's own
        source hosts) is not opened at all; its evidence is marked blocked."""
        hosts = (*BLOCKED_DOMAINS, *blocked)
        self._blocked = tuple(blocked)
        again = {e.source for j in book.journeys for e in j.evidence
                 if e.source and e.checked is Checked.UNREACHABLE
                 and self._pages.get(e.source) is None
                 and self._tries.get(e.source, 0) < TRIES and not on_host(e.source, hosts)}
        todo = again | {e.source for j in book.journeys for e in j.evidence
                        if e.source and e.checked is Checked.NOT_CHECKED}
        fresh = [url for url in todo
                 if (url not in self._pages or url in again) and not on_host(url, hosts)]
        for url, text in zip(fresh, _read_all(self._load, fresh, self._workers), strict=True):
            self._pages[url] = text
            if text is None:
                self._tries[url] = self._tries.get(url, 0) + 1
        open_to = (Checked.NOT_CHECKED, Checked.UNREACHABLE)
        for journey in book.journeys:
            # by page and quote: two quotes from one page can have different verdicts
            results = {(e.source, e.quote): self._verdict(e.quote, self._pages.get(e.source),
                                                          on_host(e.source, hosts))
                       for e in journey.evidence
                       if e.source in todo and e.checked in open_to
                       and (e.checked is Checked.NOT_CHECKED or e.source in again)}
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
        if quote_on_page(quote, text):
            return Checked.FOUND
        if text.endswith(CUT):              # the quote may be in the part not read
            return Checked.UNREACHABLE
        # a page with almost no text (one a script builds) was not really read: what it
        # says is not known, which is not the same as the quote missing from it
        return Checked.NOT_FOUND if len(_words(text)) >= MIN_PAGE_WORDS else Checked.UNREACHABLE

    def _load(self, url: str) -> str | None:
        """The page's text: from the kept copy, else read now, within PAGE_SECONDS in all.
        A copy that cannot be read or written is done without: the page is read again."""
        cached = self._cache_file(url)
        try:
            if (cached is not None and cached.is_file()
                    and time.time() - cached.stat().st_mtime < CACHE_DAYS * 86400):
                return cached.read_text(encoding="utf-8")
        except (OSError, ValueError) as err:
            log.debug("source check could not read its copy of %s: %s", url, err)
        text = _in_time(self._fetch or partial(fetch_public_page, blocked=self._blocked),
                        url, PAGE_SECONDS)
        try:
            if text is not None and cached is not None:
                cached.parent.mkdir(parents=True, exist_ok=True)
                # written whole or not at all: a cut-off copy would be trusted later
                part = cached.with_name(f"{cached.name}.{os.getpid()}.part")
                part.write_text(text, encoding="utf-8")
                os.replace(part, cached)
        except OSError as err:
            log.debug("source check could not keep a copy of %s: %s", url, err)
        return text

    def _cache_file(self, url: str) -> Path | None:
        if self._cache_dir is None:
            return None
        name = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:20]
        return self._cache_dir / f"{name}.txt"


# ---- fetching -------------------------------------------------------------------------

def _read_all(load: Fetch, urls: list[str], workers: int) -> list[str | None]:
    """`load` of each url, read by `workers` threads at a time. The threads are daemons and
    the caller waits in short steps, so a second Ctrl-C ends the program at once: it does
    not wait for pages still being read (up to PAGE_SECONDS each)."""
    out: list[str | None] = [None] * len(urls)
    todo = iter(range(len(urls)))
    lock = threading.Lock()

    def work() -> None:
        while True:
            with lock:
                i = next(todo, None)
            if i is None:
                return
            out[i] = load(urls[i])

    threads = [threading.Thread(target=work, name="journey-source-check", daemon=True)
               for _ in range(max(1, min(workers, len(urls))))]
    for thread in threads:
        thread.start()
    for thread in threads:
        while thread.is_alive():
            thread.join(0.2)
    return out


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
    return public_address(host) is not None


def public_address(host: str) -> str | None:
    """One address of `host` to connect to, looked up once: None unless every address
    it resolves to is on the public internet."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return None
    found = [str(info[4][0]) for info in infos]
    return found[0] if found and all(_public(a) for a in found) else None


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


def _pin(kind: type[http.client.HTTPConnection], address: str
         ) -> Callable[..., http.client.HTTPConnection]:
    """Connections of `kind` that go to `address`, whatever their host name says (the
    name is still sent, and still checked against the certificate)."""
    def connection(host: str, **more: object) -> http.client.HTTPConnection:
        made = kind(host, **more)  # type: ignore[arg-type]

        def to_address(where: tuple[str, int], *rest: object) -> socket.socket:
            return socket.create_connection((address, where[1]), *rest)  # type: ignore[arg-type]

        made._create_connection = to_address  # type: ignore[attr-defined]
        return made
    return connection


class _PinnedHTTP(urllib.request.HTTPHandler):
    def __init__(self, address: str) -> None:
        super().__init__()
        self._address = address

    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_pin(http.client.HTTPConnection, self._address), req)


class _PinnedHTTPS(urllib.request.HTTPSHandler):
    def __init__(self, address: str) -> None:
        super().__init__(context=_tls())
        self._address = address

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_pin(http.client.HTTPSConnection, self._address), req,
                            context=self._context)  # type: ignore[attr-defined]


def _opener(address: str) -> urllib.request.OpenerDirector:
    """An opener that connects only to `address` and uses no proxy."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect,
                                       _PinnedHTTP(address), _PinnedHTTPS(address))


def _address_to_read(url: str, blocked: tuple[str, ...] = ()) -> str | None:
    """The checked address to connect to for `url`, or None when it must not be read."""
    parts = urlsplit(url)
    # a redirect to a code host (or to the app's own source host, `blocked`) is not
    # followed either
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or on_host(url, (*BLOCKED_DOMAINS, *blocked))):
        return None
    return public_address(parts.hostname)


Send = Callable[[urllib.request.Request, str], "urllib.request._UrlopenRet"]


def _open(url: str, send: Send | None = None, robots: Callable[[str], bool] | None = None,
          blocked: tuple[str, ...] = ()) -> "urllib.request._UrlopenRet":
    """Open `url`, following at most MAX_HOPS redirects. Every address, the first and each
    one a redirect names, must be a public web address, and one `robots` allows (when
    given), before a request goes to it; `send` connects to the address that was checked."""
    send = send or (lambda request, address: _opener(address).open(request,
                                                                   timeout=TIMEOUT_S))
    for _ in range(MAX_HOPS + 1):
        address = _address_to_read(url, blocked)
        if address is None:
            raise ValueError("not a public web address")
        if robots is not None and not robots(url):
            raise ValueError("its site's robots.txt does not allow it")
        request = urllib.request.Request(url, headers={   # noqa: S310
            "User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"})
        try:
            return send(request, address)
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
    with _robots_lock:
        reading = _robots_reading.setdefault(root, threading.Lock())
    with reading:               # threads asking about one site wait for one read of it
        parser = _robots.get(root) or _read_robots(root)
        _robots[root] = parser
    return parser.can_fetch(USER_AGENT, url)


def _read_robots(root: str) -> RobotFileParser:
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
    return parser


def fetch_public_page(url: str, blocked: tuple[str, ...] = ()) -> str | None:
    """The text of a public web page, or None when it must not or cannot be read. The
    first address and every one a redirect names are held to the same rules, robots.txt
    included, and none may be on a host in `blocked` (the app's own source hosts)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    try:
        with _open(url, robots=_allowed_by_robots, blocked=blocked) as response:
            kind = response.headers.get_content_type()
            if not (kind.startswith("text/") or kind.endswith(("json", "xml"))):
                return None
            raw = response.read(MAX_BYTES + 1)
            charset = response.headers.get_content_charset() or _meta_charset(raw)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    cut = len(raw) > MAX_BYTES
    try:
        markup = raw[:MAX_BYTES].decode(charset, errors="replace")
    except LookupError:                      # a charset Python does not know
        markup = raw[:MAX_BYTES].decode("utf-8", errors="replace")
    text = page_text(markup)
    return text + CUT if cut else text
