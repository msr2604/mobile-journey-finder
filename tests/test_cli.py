"""The `journey-finder` command, with a stand-in model and stand-in web pages."""

import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from journey_core.book import Checked, Journey
from journey_core.catalog import Platform, read_catalog
from journey_core.llm import Request
from journey_core.testing import FakeLLM

from example import APP_TOML, wikipedia
from journey_finder import cli, find_journeys, finder
from journey_finder.finder import ModelCalls
from journey_finder.sources import SourceChecker

HELP = "https://example.org/help/reading-lists"
PAGES = {HELP: "Reading lists. Tap the bookmark icon to save an article for later. "
               "Saved articles are available offline, even without a connection."}


def add(name: str, quote: str, importance: float = 0.5) -> dict[str, Any]:
    return {"op": "add", "id": "", "name": name, "goal": f"wants to {name.lower()}",
            "steps": ["open an article", "tap the bookmark icon"], "importance": importance,
            "needs_account": False, "reason": "help page",
            "sources": [{"url": HELP, "quote": quote}]}


def answer(request: Request) -> dict[str, Any]:
    if not request.web:                       # the tidy-up and the quote repair
        return {"ops": [], "fixes": []}
    return {"ops": [add("Save an article for later", "save an article for later", 0.9),
                    add("Read offline", "read anything you like on the moon")]}


def run(tmp_path: Path, *more: str, llm: FakeLLM | None = None) -> tuple[int, Path]:
    out = tmp_path / "found"
    code = cli.main([str(APP_TOML), "--out", str(out), "--rounds", "1", *more],
                    llm=llm or FakeLLM(answer), checker=SourceChecker(fetch=PAGES.get))
    return code, out


def test_it_finds_journeys_checks_their_quotes_and_says_what_it_found(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(tmp_path)
    assert code == 0
    said = capsys.readouterr().out
    assert "2 journeys found" in said
    assert "1 found on the page, 1 NOT found on the page" in said
    assert "still missing, roughly" in said
    assert (out / "events.jsonl").is_file()
    assert list((out / "research").glob("round-01-*.json"))
    saved = json.loads((out / "book.json").read_text(encoding="utf-8"))
    assert (saved["app"], saved["platform"]) == ("wikipedia", "android")
    journeys = {j["name"]: Journey.from_dict(j) for j in saved["journeys"]}
    assert journeys["Save an article for later"].evidence[0].checked is Checked.FOUND
    assert journeys["Read offline"].evidence[0].checked is Checked.NOT_FOUND


def test_json_prints_the_list_alone_on_stdout(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run(tmp_path, "--json")
    assert code == 0
    printed = capsys.readouterr()
    saved = json.loads(printed.out)
    assert len(saved["journeys"]) == 2
    assert "journeys found" in printed.err


def test_show_reads_the_list_back_in_plain_words(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out = run(tmp_path)
    capsys.readouterr()
    assert cli.main(["show", str(out)]) == 0
    text = capsys.readouterr().out
    assert text.startswith("wikipedia on Android: 2 journeys")
    assert text.index("Save an article for later") < text.index("Read offline")  # by importance
    assert f'{HELP} "save an article for later": found on the page' in text
    assert "1) open an article" in text
    assert "backed by a quote found on its page: 1 of 2" in text
    assert "Read offline   (importance 0.5)   [no quote found on its page yet]" in text
    assert cli.main(["show", str(out / "book.json")]) == 0     # the file itself works too


def test_a_second_run_adds_to_the_list_rather_than_starting_over(tmp_path: Path) -> None:
    run(tmp_path)
    llm = FakeLLM(answer)
    run(tmp_path, llm=llm)
    first = next(r for r in llm.requests if r.web)
    assert "Save an article for later" in first.prompt       # the probe saw the earlier list
    saved = json.loads((tmp_path / "found" / "book.json").read_text(encoding="utf-8"))
    assert len(saved["journeys"]) == 2


def test_the_model_is_asked_with_the_app_from_the_file_and_code_hosts_blocked(
        tmp_path: Path) -> None:
    llm = FakeLLM(answer)
    run(tmp_path, llm=llm)
    probe = next(r for r in llm.requests if r.web)
    assert "Wikipedia" in probe.prompt
    assert "github.com" in probe.blocked_domains


def test_ctrl_c_stops_before_the_next_round_and_keeps_what_was_found(tmp_path: Path) -> None:
    asked = {"n": 0}

    def stop_after_one() -> bool:
        asked["n"] += 1
        return asked["n"] > 1             # no to the check before round 1, yes after it

    result = find_journeys(wikipedia(), Platform.ANDROID, tmp_path, llm=FakeLLM(answer),
                           checker=SourceChecker(fetch=PAGES.get), should_stop=stop_after_one)
    assert result.stopped.startswith("stopped by a person")
    assert result.rounds == 1
    assert result.journeys == 2
    assert (tmp_path / "book.json").is_file()


def test_a_second_ctrl_c_stops_at_once_and_still_reports_what_was_kept(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def interrupted(request: Request) -> dict[str, Any]:
        if request.web and "Save an article" in request.prompt:
            raise KeyboardInterrupt
        return answer(request)

    code, _ = run(tmp_path, "--rounds", "3", "--parallel", "1",
                    llm=FakeLLM(interrupted))
    assert code == 130
    said = capsys.readouterr().out
    assert "2 journeys found" in said
    assert "stopped at once (Ctrl-C" in said


@pytest.mark.parametrize(("args", "words"), [
    (["missing.toml"], "is not a file"),
    ([str(APP_TOML), "--app", "nope"], "unknown app 'nope'"),
])
def test_setup_mistakes_are_said_plainly(args: list[str], words: str,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(args, llm=FakeLLM(answer)) == 2
    assert words in capsys.readouterr().err


def test_a_file_with_several_apps_needs_app_and_a_platform_needs_its_package(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    two = tmp_path / "apps.toml"
    two.write_text(APP_TOML.read_text(encoding="utf-8") + '\n[[app]]\nid = "web-only"\n'
                   'name = "Web only"\nios_bundle = "org.example.web"\n', encoding="utf-8")
    assert cli.main([str(two)], llm=FakeLLM(answer)) == 2
    assert "pick one with --app (wikipedia, web-only)" in capsys.readouterr().err
    assert cli.main([str(two), "--app", "web-only", "--platform", "android"],
                    llm=FakeLLM(answer)) == 2
    assert "web-only has no android_package" in capsys.readouterr().err


def test_show_without_a_list_says_where_it_looked(tmp_path: Path,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["show", str(tmp_path)]) == 2
    assert "no journey list in" in capsys.readouterr().err


@pytest.mark.parametrize(("journeys", "words"), [
    ([{"name": "Save an article"}], "journey number 1 in this list cannot be read"),
    ([{"id": "save", "name": "Save", "status": "lost"}], "journey save in this list"),
    (["Save an article"], "journey number 1 in this list cannot be read"),
    ({"save": {}}, "'journeys' must be a list"),
])
def test_show_says_a_damaged_list_in_one_line(journeys: Any, words: str, tmp_path: Path,
                                              capsys: pytest.CaptureFixture[str],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["/usr/local/bin/journey-finder"])
    (tmp_path / "book.json").write_text(json.dumps(
        {"app": "wikipedia", "platform": "android", "journeys": journeys}), encoding="utf-8")
    assert cli.main(["show", str(tmp_path)]) == 2
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err.startswith(f"journey-finder: {tmp_path / 'book.json'}: ")
    assert words in printed.err
    assert printed.err.count("\n") == 1


def test_the_example_app_file_is_valid() -> None:
    app = wikipedia()
    assert (app.id, app.android_package) == ("wikipedia", "org.wikipedia")
    assert app.sites


def test_a_kill_or_a_closed_terminal_ends_the_model_calls() -> None:
    ended: list[bool] = []
    with cli.CtrlC(lambda: ended.append(True)) as ctrl_c, \
            pytest.raises(KeyboardInterrupt):
        os.kill(os.getpid(), signal.SIGTERM)        # the handler raises before the next line
    assert ended == [True]
    assert ctrl_c.ended_by == signal.SIGTERM
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


def test_stop_does_not_wait_for_a_lock_its_own_thread_holds() -> None:
    """A second Ctrl-C runs `stop` from a signal handler, which may interrupt this thread
    inside `run` while it holds the lock: a plain lock would then wait forever."""
    calls = ModelCalls()
    with calls._lock:
        assert calls._lock.acquire(blocking=False)      # the same thread may take it again
        calls._lock.release()
        calls.stop()
    assert calls._stopped


def test_stop_ends_every_call_when_the_set_changes_under_it(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = ModelCalls()
    running: list[Any] = [object(), object(), object()]
    calls._running.update(running)
    ended: list[Any] = []

    def end(process: Any) -> None:
        ended.append(process)
        calls._running.discard(process)                 # as `run` does when a call ends

    monkeypatch.setattr(finder, "_end", end)
    calls.stop()
    assert len(ended) == len(running)


def test_the_quick_start_app_file_is_complete(tmp_path: Path) -> None:
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    block = readme.split("cat > app.toml <<'EOF'\n", 1)[1].split("EOF\n", 1)[0]
    (tmp_path / "app.toml").write_text(block, encoding="utf-8")
    assert read_catalog(tmp_path / "app.toml")[0].android_package == "org.wikipedia"


def test_the_backend_is_a_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JOURNEY_BACKEND", raising=False)
    made: list[str] = []

    def make(backend: str, model: str, effort: str, **more: object) -> FakeLLM:
        made.append(backend)
        return FakeLLM(answer)

    monkeypatch.setattr(cli, "make_llm", make)
    out = tmp_path / "found"
    args = [str(APP_TOML), "--out", str(out), "--rounds", "1"]
    assert cli.main([*args, "--backend", "api"], checker=SourceChecker(fetch=PAGES.get)) == 0
    assert cli.main(args, checker=SourceChecker(fetch=PAGES.get)) == 0
    assert made == ["api", "plan"]
    with pytest.raises(SystemExit):
        cli.main([*args, "--backend", "local"])


@pytest.mark.parametrize("typed", ["journey-finder", "mobile-journey-finder"])
def test_help_version_and_messages_name_the_command_that_was_typed(
        typed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", [f"/usr/local/bin/{typed}"])
    for args, start in ((["--version"], f"{typed} {cli.__version__}"),
                        (["--help"], f"usage: {typed} [-h]"),
                        (["show", "--help"], f"usage: {typed} show [-h]")):
        with pytest.raises(SystemExit):
            cli.main(args)
        assert capsys.readouterr().out.startswith(start)
    assert cli.main(["show", str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith(f"{typed}: no journey list in")
    run(tmp_path)
    assert f"read it: {typed} show " in capsys.readouterr().out


def test_help_shows_an_app_file_since_an_install_has_no_examples_folder(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    said = capsys.readouterr().out
    assert "examples/" not in said
    shown = said.split("APP.toml, at its shortest:\n", 1)[1].split("\n\n", 1)[0]
    (tmp_path / "app.toml").write_text(shown, encoding="utf-8")
    assert cli.pick_app(tmp_path / "app.toml", "").android_package == "org.wikipedia"
    assert cli.main([str(tmp_path / "missing.toml")]) == 2
    assert "examples/" not in capsys.readouterr().err


@pytest.mark.parametrize(("signals", "code"), [
    ((signal.SIGINT, signal.SIGINT), 130), ((signal.SIGTERM,), 143)])
def test_stopping_at_once_does_not_wait_for_calls_that_cannot_be_ended(
        signals: tuple[int, ...], code: int, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    """A call through the API is not a process, so nothing ends it: a second Ctrl-C or a
    kill leaves it behind. The threads that wait for calls do not hold the program open."""
    started, release = threading.Event(), threading.Event()

    def slow(request: Request) -> dict[str, Any]:
        if request.web:
            started.set()
            release.wait(30)                          # a call that takes its time
        return answer(request)

    def stop() -> None:
        started.wait(10)
        for signum in signals:
            os.kill(os.getpid(), signum)
            time.sleep(0.3)                           # the first Ctrl-C is taken in first

    threading.Thread(target=stop, daemon=True).start()
    began = time.monotonic()
    try:
        exit_code, _ = run(tmp_path, "--backend", "api", llm=FakeLLM(slow))
        waited = time.monotonic() - began
        probes = [t for t in threading.enumerate() if t.name == "journey-probe"]
    finally:
        release.set()
    assert exit_code == code
    assert waited < 10
    assert probes                                     # still in flight when it returned,
    assert all(t.daemon for t in probes)              # and Python will not wait for them
    said = capsys.readouterr().out
    assert "stopped at once" in said
    assert "they are billed" in said


def test_the_cost_of_the_calls_is_shown_and_is_in_the_json(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Each reply says what it cost. On the plan backend that is what the calls would
    cost at list prices; on the api backend it is what the key is billed."""
    code, out = run(tmp_path / "plan", "--rounds", "1", "--parallel", "2",
                    llm=FakeLLM(answer, cost_usd=0.25))
    assert code == 0
    assert ("model cost: $1.00 at API list prices (what the calls would cost; on a Claude "
            "plan you pay the plan)") in capsys.readouterr().out   # 2 probes, repair, tidy-up
    kept = json.loads((out / "research" / "round-01-tidy.json").read_text(encoding="utf-8"))
    assert kept["cost_usd"] == 0.25
    run(tmp_path / "api", "--rounds", "1", "--parallel", "2", "--backend", "api", "--json",
        llm=FakeLLM(answer, cost_usd=0.25))
    printed = capsys.readouterr()
    assert "model cost: $1.00 at API list prices, billed to your API key" in printed.err
    assert json.loads(printed.out)["cost_usd"] == 1.0
