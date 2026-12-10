"""Fixes from a review: Ctrl-C, the stop rule, exit codes, the loose quote match, pages
with almost no text, tags with ">" in them, and connecting only to the checked address."""

import http.client
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from journey_core.book import BookStore, Checked
from journey_core.catalog import Platform
from journey_core.errors import PlanLimitError
from journey_core.llm import Request
from journey_core.stopping import QuietWindow
from journey_core.testing import FakeClock, FakeLLM, failing
from journey_core.workspace import AppSpace

from example import APP_TOML, wikipedia
from journey_finder import Researcher, cli, sources
from journey_finder.finder import ModelCalls
from journey_finder.researcher import ASKED, DONE, NO_ANSWER, PAUSED
from journey_finder.sources import SourceChecker, page_text, quote_on_page

HELP = "https://help.example/lists"
PAGE = ("Reading lists. Tap the bookmark icon to save an article to a reading list. Saved "
        "articles are available offline, even without a connection. Lists can be shared "
        "with friends. Search works on 300 languages and does not need an account.")


def add(name: str) -> dict[str, Any]:
    return {"op": "add", "id": "", "name": name, "goal": f"wants to {name.lower()}",
            "steps": ["open the app", "do it"], "importance": 0.5, "needs_account": False,
            "reason": "help page", "sources": [HELP]}


def researcher(tmp_path: Path, llm: FakeLLM, clock: FakeClock, rounds: int = 12) -> Researcher:
    space = AppSpace(tmp_path)
    book = BookStore(space, clock=clock.now).open("wikipedia", "android")
    return Researcher(llm, book, space, QuietWindow(120, clock), parallel=1, max_rounds=rounds)


# ---- the stop rule -------------------------------------------------------------------------

def test_one_empty_round_does_not_end_research(tmp_path: Path) -> None:
    clock = FakeClock()
    finds = {1: "Search", 3: "Save an article"}       # round 2 finds nothing, round 3 does
    state = {"round": 0}

    def answer(request: Request) -> dict[str, Any]:
        if not request.web:
            return {"summary": "", "ops": []}
        state["round"] += 1
        found = finds.get(state["round"])
        return {"summary": "", "ops": [add(found)] if found else [], "also_found": []}

    result = researcher(tmp_path, FakeLLM(answer, clock, seconds=300), clock).run(
        wikipedia(), Platform.ANDROID)
    assert result.journeys == 2                        # round 3 was reached
    assert result.rounds == 11                         # every angle asked once, then: stop
    assert result.ended == DONE


def test_rounds_nobody_answered_do_not_count_towards_the_limit(tmp_path: Path) -> None:
    clock = FakeClock()
    calls = {"web": 0}

    def answer(request: Request) -> dict[str, Any] | Exception:
        if not request.web:
            return {"summary": "", "ops": []}
        calls["web"] += 1
        if calls["web"] == 1:
            return failing("network down")
        return {"summary": "", "ops": [add(f"Journey {calls['web']}")], "also_found": []}

    result = researcher(tmp_path, FakeLLM(answer, clock, seconds=10), clock, rounds=2).run(
        wikipedia(), Platform.ANDROID)
    assert calls["web"] == 3                           # one dead round, then two answered
    assert result.rounds == 2
    assert result.journeys == 2


def test_why_research_ended_is_given_for_a_program(tmp_path: Path) -> None:
    clock = FakeClock()
    paused = researcher(tmp_path / "a", FakeLLM(lambda r: PlanLimitError("limit"), clock),
                        clock).run(wikipedia(), Platform.ANDROID)
    silent = researcher(tmp_path / "b", FakeLLM(lambda r: failing("down"), clock),
                        clock).run(wikipedia(), Platform.ANDROID)
    assert (paused.ended, silent.ended) == (PAUSED, NO_ANSWER)


# ---- exit codes and Ctrl-C -----------------------------------------------------------------

def run(tmp_path: Path, llm: FakeLLM, *more: str) -> int:
    return cli.main([str(APP_TOML), "--out", str(tmp_path / "found"), "--parallel", "1",
                     *more], llm=llm, checker=SourceChecker(fetch={HELP: PAGE}.get))


def test_a_paused_run_does_not_exit_like_a_finished_one(tmp_path: Path) -> None:
    assert run(tmp_path, FakeLLM(lambda r: PlanLimitError("usage limit reached"))) == 3
    assert run(tmp_path / "b", FakeLLM(lambda r: failing("network down"))) == 3


def test_the_first_ctrl_c_finishes_the_round_then_stops(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def answer(request: Request) -> dict[str, Any]:
        if not request.web:
            return {"ops": [], "fixes": []}
        os.kill(os.getpid(), signal.SIGINT)           # Ctrl-C while the search runs
        time.sleep(0.05)
        return {"ops": [add("Save an article")], "also_found": []}

    assert run(tmp_path, FakeLLM(answer), "--rounds", "5") == 130
    said = capsys.readouterr()
    assert "1 journeys found" in said.out or "1 journey found" in said.out
    assert "stopped after 1 round: stopped by a person" in said.out


@pytest.mark.parametrize("seconds", ["0", "-5", "nan"])
def test_quiet_seconds_must_be_more_than_nothing(tmp_path: Path, seconds: str) -> None:
    with pytest.raises(SystemExit) as stop:
        run(tmp_path, FakeLLM(lambda r: {}), "--quiet-seconds", seconds)
    assert stop.value.code == 2


def test_model_calls_run_apart_from_ctrl_c_and_end_on_stop() -> None:
    calls = ModelCalls()
    done = calls.run([sys.executable, "-c", "import os; print(input(), os.getpgid(0))"],
                     input="hello", capture_output=True, text=True, timeout=30)
    said, group = done.stdout.split()
    assert said == "hello"
    assert int(group) != os.getpgid(0)                 # a group of its own: no terminal Ctrl-C

    ended: list[subprocess.CompletedProcess[Any]] = []
    slow = threading.Thread(target=lambda: ended.append(calls.run(
        [sys.executable, "-c", "import time; time.sleep(60)"], capture_output=True,
        timeout=60)))
    started = time.monotonic()
    slow.start()
    time.sleep(0.5)
    calls.stop()                                       # the second Ctrl-C
    slow.join(10)
    assert ended
    assert ended[0].returncode != 0
    assert time.monotonic() - started < 10
    late = calls.run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=60)
    assert late.returncode != 0                        # one started after stop ends at once


# ---- quotes --------------------------------------------------------------------------------

def test_a_long_quote_with_a_not_added_or_dropped_is_not_found() -> None:
    real = ("Tap the bookmark icon to save an article to a reading list. Saved articles are "
            "available offline, even without a connection.")
    assert quote_on_page(real.replace("Saved articles", "Saved  articles"), PAGE)
    assert not quote_on_page(real.replace("are available", "are not available"), PAGE)
    flipped = "Search works on 300 languages and does need an account to use it at all"
    assert not quote_on_page(flipped, PAGE)
    assert not quote_on_page("Search works on 200 languages and does not need an account", PAGE)
    # a reflowed page that says "without" where the quote says "with no" still counts
    assert quote_on_page(real.replace("without a", "with no"), PAGE)


def test_two_places_on_a_page_stitched_together_are_not_found() -> None:
    first = " ".join(f"one{i}" for i in range(12))
    second = " ".join(f"two{i}" for i in range(12))
    page = f"{first} {' '.join(f'gap{i}' for i in range(200))} {second}"
    assert quote_on_page(first, page)
    assert not quote_on_page(f"{first} {second}", page)


def test_chinese_and_japanese_quotes_can_be_found() -> None:
    page = "使用书签图标将文章保存到阅读列表。已保存的文章可以离线阅读。"
    assert quote_on_page("已保存的文章可以离线阅读", page)
    assert not quote_on_page("已保存的文章不可以离线阅读", page)
    assert not quote_on_page("文章", page)                # two characters are on any page
    assert quote_on_page("記事をオフラインで読む", "保存した記事をオフラインで読むことができます")


# ---- pages ---------------------------------------------------------------------------------

def test_a_gt_sign_inside_an_attribute_does_not_leak_its_text() -> None:
    assert "hidden words" not in page_text('<a title="a>hidden words">link</a>')
    assert page_text("<p class='x>y'>shown</p>").split() == ["shown"]
    assert "3 > 2" in page_text("<p>3 > 2</p>")


def test_a_page_with_almost_no_text_is_not_read_rather_than_missing_the_quote() -> None:
    assert SourceChecker._verdict("save an article", "You need to enable JavaScript.") \
        is Checked.UNREACHABLE
    assert SourceChecker._verdict("delete your reading history", PAGE) is Checked.NOT_FOUND
    assert SourceChecker._verdict("enable JavaScript to", "Please enable JavaScript to run") \
        is Checked.FOUND


# ---- connecting ----------------------------------------------------------------------------

def test_the_connection_goes_to_the_address_that_was_checked(
        monkeypatch: pytest.MonkeyPatch) -> None:
    dialled: list[tuple[str, int]] = []

    def dial(where: tuple[str, int], *rest: object) -> socket.socket:
        dialled.append(where)
        raise OSError("not really")

    monkeypatch.setattr(socket, "create_connection", dial)
    connection = sources._pin(http.client.HTTPConnection, "93.184.215.14")("example.org",
                                                                          timeout=1)
    with pytest.raises(OSError, match="not really"):
        connection.connect()
    assert dialled == [("93.184.215.14", 80)]          # not a second look-up of the name
    assert connection.host == "example.org"            # the name is still sent


def test_open_hands_the_checked_address_to_the_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    looked_up: list[str] = []

    def address(host: str) -> str:
        looked_up.append(host)
        return "93.184.215.14"

    monkeypatch.setattr(sources, "public_address", address)
    sent: list[str] = []

    def send(request: urllib.request.Request, checked: str) -> Any:
        sent.append(checked)
        return "the page"

    assert sources._open("https://example.org/a", send) == "the page"
    assert (looked_up, sent) == (["example.org"], ["93.184.215.14"])


def test_a_name_with_any_private_address_gives_no_address(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(host: str, *args: object, **kwargs: object) -> list[Any]:
        return [(0, 0, 0, "", ("93.184.215.14", 0)), (0, 0, 0, "", ("10.0.0.5", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    assert sources.public_address("mixed.example") is None


def test_robots_txt_is_read_once_when_threads_ask_together(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "_robots", {})
    monkeypatch.setattr(sources, "_robots_reading", {})
    reads: list[str] = []
    real = sources._read_robots

    def slow(root: str) -> Any:
        reads.append(root)
        time.sleep(0.2)
        return real.__globals__["RobotFileParser"]()

    monkeypatch.setattr(sources, "_read_robots", slow)
    threads = [threading.Thread(target=sources._allowed_by_robots,
                                args=(f"https://example.org/{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert reads == ["https://example.org"]


def test_the_cli_names_its_exit_codes() -> None:
    assert cli.EXIT == {ASKED: 130, PAUSED: 3, NO_ANSWER: 3}
