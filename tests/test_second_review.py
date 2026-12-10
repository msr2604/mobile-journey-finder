"""Fixes from a second review: a failed search angle is tried again, a timed-out call
ends with everything it started, inline tags keep words whole, kept page copies expire
and are written whole, and one reply cannot flood the list."""

import email.message
import io
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from journey_core.book import BookStore
from journey_core.catalog import Platform
from journey_core.llm import Request
from journey_core.stopping import QuietWindow
from journey_core.testing import FakeClock, FakeLLM, failing
from journey_core.workspace import AppSpace

from example import wikipedia
from journey_finder import Researcher, sources
from journey_finder.finder import ModelCalls
from journey_finder.lenses import FIRST_ROUND
from journey_finder.researcher import MAX_ADDED
from journey_finder.sources import CUT, MAX_BYTES, SourceChecker, fetch_public_page, page_text

APP = wikipedia()


def add(name: str) -> dict[str, Any]:
    return {"op": "add", "id": "", "name": name, "goal": f"wants to {name.lower()}",
            "steps": ["open the app", "do it"], "importance": 0.5, "needs_account": False,
            "reason": "help page", "sources": ["https://example.org/help"]}


def researcher(tmp_path: Path, llm: FakeLLM, clock: FakeClock, rounds: int = 12) -> Researcher:
    space = AppSpace(tmp_path)
    book = BookStore(space, clock=clock.now).open(APP.id, "android")
    return Researcher(llm, book, space, QuietWindow(120, clock), parallel=2, max_rounds=rounds)


def lens_of(request: Request) -> str:
    return next((lens.key for lens in FIRST_ROUND if lens.brief in request.prompt), "later")


# ---- a search angle that failed --------------------------------------------------------------
def test_an_angle_whose_search_failed_is_searched_once_more(tmp_path: Path) -> None:
    clock = FakeClock()
    asked: list[str] = []

    def answer(request: Request) -> dict[str, Any] | Exception:
        if not request.web:
            return {"summary": "", "ops": []}
        asked.append(lens_of(request))
        if lens_of(request) == "purpose":
            if asked.count("purpose") <= 2:              # the call and its own retry
                return failing("the web tool timed out")
            return {"summary": "", "ops": [add("Read an article")]}
        return {"summary": "", "ops": []}

    llm = FakeLLM(answer, clock, seconds=150)
    result = researcher(tmp_path, llm, clock).run(APP, Platform.ANDROID)
    assert asked.count("purpose") == 3
    assert asked[3] == "purpose"                       # the very next round, on its own
    assert result.journeys == 1


def test_an_angle_that_always_fails_is_retried_once_not_forever(tmp_path: Path) -> None:
    clock = FakeClock()
    asked: list[str] = []

    def answer(request: Request) -> dict[str, Any] | Exception:
        if not request.web:
            return {"summary": "", "ops": []}
        asked.append(lens_of(request))
        if lens_of(request) == "purpose":
            return failing("the web tool timed out")
        return {"summary": "", "ops": []}

    llm = FakeLLM(answer, clock, seconds=150)
    result = researcher(tmp_path, llm, clock).run(APP, Platform.ANDROID)
    assert asked.count("purpose") == 4                 # two rounds, each call tried twice
    assert result.ended == "done"
    # the first round lost an angle, so it is not one of the two quiet rounds
    assert result.rounds >= 3


# ---- one reply cannot flood the list ---------------------------------------------------------
def test_one_reply_adds_at_most_max_added_journeys(tmp_path: Path) -> None:
    clock = FakeClock()
    flood = [add(f"Journey number {i}") for i in range(MAX_ADDED + 10)]

    def answer(request: Request) -> dict[str, Any]:
        if not request.web:
            return {"summary": "", "ops": []}
        return {"summary": "", "ops": flood if lens_of(request) == "purpose" else []}

    llm = FakeLLM(answer, clock, seconds=150)
    result = researcher(tmp_path, llm, clock, rounds=1).run(APP, Platform.ANDROID)
    assert result.journeys == MAX_ADDED


# ---- a call that is ended ends with everything it started ------------------------------------
@pytest.mark.skipif(not hasattr(os, "killpg"), reason="process groups are POSIX")
def test_a_timed_out_call_ends_the_processes_it_started(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    script = ("import subprocess, sys, time\n"
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
              f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
              "time.sleep(60)\n")
    with pytest.raises(subprocess.TimeoutExpired):
        ModelCalls().run([sys.executable, "-c", script], capture_output=True, timeout=3)
    child = int(pid_file.read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(child, 9)
        pytest.fail("the process the call started outlived it")


# ---- page text -------------------------------------------------------------------------------
def test_inline_tags_keep_a_word_whole_and_blocks_still_part_words() -> None:
    assert "unbelievable" in page_text("<p>un<b>believ</b>able</p>")
    assert "a link here" in " ".join(page_text('<p>a <a href="/x">link</a> here</p>').split())
    assert page_text("<p>one</p><p>two</p>").split() == ["one", "two"]
    assert page_text("<li>one</li><li>two</li>").split() == ["one", "two"]


# ---- kept copies of pages --------------------------------------------------------------------
def test_a_kept_copy_is_used_while_fresh_and_read_again_when_old(tmp_path: Path) -> None:
    reads: list[str] = []

    def fetch(url: str) -> str:
        reads.append(url)
        return f"text {len(reads)}"

    checker = SourceChecker(fetch=fetch, cache_dir=tmp_path)
    assert checker._load("https://example.org/a") == "text 1"
    assert SourceChecker(fetch=fetch, cache_dir=tmp_path)._load("https://example.org/a") \
        == "text 1"                                    # the kept copy
    [kept] = list(tmp_path.iterdir())                  # one file, no half-written part
    old = time.time() - (sources.CACHE_DAYS + 1) * 86400
    os.utime(kept, (old, old))
    assert SourceChecker(fetch=fetch, cache_dir=tmp_path)._load("https://example.org/a") \
        == "text 2"
    assert len(reads) == 2


# ---- reading a page --------------------------------------------------------------------------
class Response:
    def __init__(self, body: bytes, charset: str) -> None:
        self.headers = email.message.Message()
        self.headers["Content-Type"] = f"text/html; charset={charset}"
        self._body = io.BytesIO(body)

    def read(self, n: int) -> bytes:
        return self._body.read(n)

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_: object) -> None:
        pass


def test_an_unknown_charset_is_read_as_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "_open", lambda url, robots=None, blocked=(): Response(
        b"<p>Saved articles are available offline</p>", "x-made-up"))
    assert fetch_public_page("https://help.example/lists") == \
        " Saved articles are available offline "


def test_a_page_cut_at_the_size_limit_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b"<p>" + b"word " * (MAX_BYTES // 5 + 100) + b"</p>"
    monkeypatch.setattr(sources, "_open",
                        lambda url, robots=None, blocked=(): Response(body, "utf-8"))
    text = fetch_public_page("https://help.example/long")
    assert text is not None
    assert text.endswith(CUT)
    # a quote missing from what was read may be in the rest: not read, not "not found"
    assert SourceChecker._verdict("tap the share button now", text).name == "UNREACHABLE"


def test_check_is_taken_as_subprocess_run_takes_it() -> None:
    calls = ModelCalls()
    with pytest.raises(subprocess.CalledProcessError):
        calls.run([sys.executable, "-c", "raise SystemExit(3)"], capture_output=True,
                  check=True)
    assert calls.run([sys.executable, "-c", "raise SystemExit(3)"]).returncode == 3
