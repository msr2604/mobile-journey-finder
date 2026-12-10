"""One call that finds an app's journeys and keeps them in a folder.

    folder/book.json       the journey list, saved after every change
    folder/events.jsonl    every change to it, in order
    folder/research/       each model reply, a copy of every page whose quote was checked,
                           and which journeys no tidy-up has answered for yet

This is what the `journey-finder` command runs; use it from Python the same way. The
journey list is saved as it grows, so stopping early (Ctrl-C, `should_stop`) keeps all
that was found.
"""

import os
import signal
import subprocess
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from journey_core.book import BookStore
from journey_core.catalog import App, Platform
from journey_core.llm import LLM, ClaudeCodeLLM
from journey_core.stopping import QuietWindow
from journey_core.workspace import AppSpace

from journey_finder.researcher import MAX_ROUNDS, Researcher, ResearchResult
from journey_finder.sources import SourceChecker

MODEL = "claude-opus-5-5"    # a Claude Code model name or alias
EFFORT = "high"              # few calls, and each one needs judgement
QUIET_SECONDS = 120.0        # stop after this long with no new journey (and a whole round)
PARALLEL = 4                 # probes in one round


class ModelCalls:
    """Runs the `claude` processes the model calls start, each in a process group of its
    own, so a Ctrl-C in the terminal reaches this program and not the searches in flight
    (Ctrl-C asks to stop after the round). `stop()` ends every call still running, for a
    second Ctrl-C; a call started after that ends at once. Give `run` to ClaudeCodeLLM as
    its runner: it takes what `subprocess.run` takes."""

    def __init__(self) -> None:
        # re-entrant: `stop` runs from a signal handler, which may interrupt this thread
        # while it holds the lock in `run`
        self._lock = threading.RLock()
        self._running: set[subprocess.Popen[Any]] = set()
        self._stopped = False

    def run(self, args: Sequence[str], *, input: str | None = None,
            capture_output: bool = False, timeout: float | None = None,
            check: bool = False, **more: Any) -> "subprocess.CompletedProcess[Any]":
        pipe = subprocess.PIPE if capture_output else None
        # core's own command (`claude ...`), started as subprocess.run would start it
        process = subprocess.Popen(args, stdin=subprocess.PIPE if input is not None else None,  # noqa: S603
                                   stdout=pipe, stderr=pipe, start_new_session=True, **more)
        with self._lock:
            self._running.add(process)
            if self._stopped:
                _end(process)
        try:
            out, err = process.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _end(process)
            process.communicate()
            raise
        finally:
            with self._lock:
                self._running.discard(process)
        if check and process.returncode:
            raise subprocess.CalledProcessError(process.returncode, args, out, err)
        return subprocess.CompletedProcess(args, process.returncode, out, err)

    def stop(self) -> None:
        """End every call still running; one started after this ends at once."""
        with self._lock:
            self._stopped = True
            for process in list(self._running):
                _end(process)


def _end(process: "subprocess.Popen[Any]") -> None:
    """End a call and everything it started: it leads a process group of its own (its pid
    is the group's id), so the whole group is killed, not only `claude` itself."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass                                 # already gone
    except AttributeError:                   # no process groups here (not POSIX)
        process.kill()


def find_journeys(app: App, platform: Platform, folder: Path, *, llm: LLM | None = None,
                  rounds: int = MAX_ROUNDS, parallel: int = PARALLEL,
                  quiet_seconds: float = QUIET_SECONDS,
                  checker: SourceChecker | None = None,
                  should_stop: Callable[[], bool] = lambda: False) -> ResearchResult:
    """Find `app`'s journeys on `platform` and keep them in `folder`. A list already there
    is added to, not started over.

    `llm`: the model; by default Claude Code on your signed-in Claude plan (never an API
    key; for the API, pass `journey_core.llm.make_llm("api", MODEL, EFFORT)`). `checker`:
    opens each cited page and looks for the quote; by default it reads the public web,
    politely (robots.txt, public addresses only)."""
    space = AppSpace(folder)
    checker = checker or SourceChecker(cache_dir=space.research / "pages")
    with BookStore(space) as store:
        book = store.open(app.id, platform.value)
        researcher = Researcher(llm or ClaudeCodeLLM(MODEL, EFFORT), book, space,
                                QuietWindow(quiet_seconds), parallel=parallel,
                                should_stop=should_stop, checker=checker, max_rounds=rounds)
        return researcher.run(app, platform)
