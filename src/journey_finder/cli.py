"""The `journey-finder` command (also installed as `mobile-journey-finder`).

    journey-finder app.toml                               find the app's journeys
    journey-finder apps.toml --app wikipedia --platform ios --out found/wiki-ios
    journey-finder show found/wiki-ios                    read a list back in plain words

APP.toml holds one or more [[app]] tables (the journey_core.catalog format; `--help` shows
one). The list is saved to FOLDER/book.json after every change, so Ctrl-C keeps all that
was found.
"""

import argparse
import json
import logging
import signal
import sys
import threading
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import FrameType, TracebackType
from typing import Any, Self

from journey_core.book import Book, Checked, Journey, read_book
from journey_core.catalog import App, Platform, find_in, read_catalog
from journey_core.errors import ConfigError, JourneyError
from journey_core.llm import BACKENDS, LLM, backend_from, make_llm
from journey_core.workspace import AppSpace

from journey_finder import __version__
from journey_finder.finder import EFFORT, MODEL, PARALLEL, QUIET_SECONDS, ModelCalls, find_journeys
from journey_finder.researcher import ASKED, MAX_ROUNDS, NO_ANSWER, PAUSED, ResearchResult
from journey_finder.sources import SourceChecker

# exit codes: 0 done (nothing new turned up, or the round limit); 2 bad input; 3 the model
# did not answer or the Claude plan's limit was reached (run it again later: it carries
# on); 130 stopped by Ctrl-C, after the round or at once; 143 or 129 a kill (SIGTERM)
# or a closed terminal (SIGHUP), which stop at once too
EXIT = {ASKED: 130, PAUSED: 3, NO_ANSWER: 3}
API = "api"                              # the backend that is billed for each call
# the shortest APP.toml, shown in --help: a `pip install` brings no examples folder
EXAMPLE = """\
APP.toml, at its shortest:
  [[app]]
  id = "wikipedia"
  name = "Wikipedia"
  android_package = "org.wikipedia"     # or ios_bundle = "org.wikimedia.wikipedia"
"""
CHECKED_WORDS = {Checked.FOUND: "found on the page", Checked.NOT_FOUND: "NOT found on the page",
                 Checked.UNREACHABLE: "page could not be read",
                 Checked.BLOCKED: "page not opened (a code host)",
                 Checked.NOT_CHECKED: "not checked yet"}


def main(argv: list[str] | None = None, llm: LLM | None = None,
         checker: SourceChecker | None = None) -> int:
    """`llm` and `checker` stand in for the model and the web in tests."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args[:1] == ["show"]:
            return show(args[1:])
        return find(args, llm, checker)
    except JourneyError as err:
        print(f"{_prog()}: {err}", file=sys.stderr)
        return 2


def _prog() -> str:
    """The command as it was typed (`journey-finder` or `mobile-journey-finder`): argparse
    works it out from how the program was started, for its own help and for our messages."""
    return argparse.ArgumentParser(add_help=False).prog


# ---- journey-finder APP.toml ------------------------------------------------------------

def find(argv: list[str], llm: LLM | None, checker: SourceChecker | None) -> int:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXAMPLE + "\nread a saved list: %(prog)s show FOLDER",
        description="Find a mobile app's user journeys in its public pages: journeys come "
                    "with their\nsources, each quote is checked on its page, and the "
                    "result of that check is\nrecorded per quote.")
    parser.add_argument("apps", type=Path, metavar="APP.toml",
                        help="one or more [[app]] tables (the shortest one is shown below)")
    parser.add_argument("--app", default="", metavar="ID",
                        help="which app in the file (needed when it holds more than one)")
    parser.add_argument("--platform", choices=[p.value for p in Platform],
                        help="default: android when the app has an android_package, else ios")
    parser.add_argument("--out", type=Path, metavar="FOLDER",
                        help="where the list is kept (default: journeys/APP-ID/PLATFORM)")
    parser.add_argument("--rounds", type=_positive, default=MAX_ROUNDS, metavar="N",
                        help=f"most research rounds (default {MAX_ROUNDS}; it usually stops "
                             "sooner, when nothing new turns up)")
    parser.add_argument("--parallel", type=_positive, default=PARALLEL, metavar="N",
                        help=f"searches at once in a round (default {PARALLEL})")
    parser.add_argument("--quiet-seconds", type=_seconds, default=QUIET_SECONDS, metavar="S",
                        help=f"stop after this long with nothing new (default {QUIET_SECONDS:.0f})")
    parser.add_argument("--model", default=MODEL, help=f"Claude model (default {MODEL})")
    parser.add_argument("--backend", choices=BACKENDS, default=None,
                        help="how the model is called: plan (the claude command, signed in "
                             "with your Claude subscription) or api (your key in "
                             "ANTHROPIC_API_KEY; every call is billed to it). Default: "
                             "JOURNEY_BACKEND, else plan")
    parser.add_argument("--effort", default=EFFORT, help=f"model effort (default {EFFORT})")
    parser.add_argument("--json", action="store_true",
                        help="print the journey list as JSON, with the run's model cost as "
                             "cost_usd (the summary goes to stderr)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    app = pick_app(args.apps, args.app)
    platform = pick_platform(app, args.platform)
    folder = args.out or Path("journeys") / app.id / platform.value
    calls = ModelCalls()
    # by default your Claude login, each call in a process group of its own, so the first
    # Ctrl-C reaches only this program and the searches in flight finish; with
    # --backend api, the Anthropic API and your key (no process: `calls` ends nothing)
    backend = backend_from(args.backend)
    llm = llm or make_llm(backend, args.model, args.effort, runner=calls.run)
    out = sys.stderr if args.json else sys.stdout
    _show_progress()
    print(f"finding {app.name}'s journeys on {platform.label}; saving to {folder} "
          "(Ctrl-C stops and keeps what was found)", file=sys.stderr)
    result: ResearchResult | None = None
    with CtrlC(calls.stop) as ctrl_c:
        try:
            result = find_journeys(app, platform, folder, llm=llm, rounds=args.rounds,
                                   parallel=args.parallel, quiet_seconds=args.quiet_seconds,
                                   checker=checker, should_stop=lambda: ctrl_c.asked)
        except KeyboardInterrupt:
            print("stopped at once", file=sys.stderr)
    saved = read_book(AppSpace(folder)) or {}
    print(summary(saved, result, folder, backend), file=out)
    if args.json:
        # what the calls that answered cost; not known for a run stopped at once
        cost = None if result is None else round(result.cost_usd, 4)
        print(json.dumps({**saved, "cost_usd": cost}, indent=1, ensure_ascii=False))
    if result is None:
        return 128 + (ctrl_c.ended_by or signal.SIGINT)
    return EXIT.get(result.ended, 0)


def pick_app(path: Path, key: str) -> App:
    if not path.is_file():
        raise ConfigError(f"{path} is not a file; it holds one or more [[app]] tables "
                          f"({_prog()} --help shows one)")
    apps = read_catalog(path)
    if not apps:
        raise ConfigError(f"{path} holds no app: each one starts with [[app]]")
    if key:
        return find_in(apps, key)
    if len(apps) > 1:
        raise ConfigError(f"{path} holds {len(apps)} apps; pick one with --app "
                          f"({', '.join(a.id for a in apps)})")
    return apps[0]


def pick_platform(app: App, asked: str | None) -> Platform:
    platform = Platform(asked) if asked else (
        Platform.ANDROID if app.android_package else Platform.IOS)
    if not app.package(platform):
        field = "android_package" if platform is Platform.ANDROID else "ios_bundle"
        raise ConfigError(f"{app.id} has no {field}, so it cannot be looked up on "
                          f"{platform.label}")
    return platform


def summary(saved: dict[str, Any], result: ResearchResult | None, folder: Path,
            backend: str = "") -> str:
    journeys = _live(saved)
    checks = Counter(e.checked for j in journeys for e in j.evidence if e.source)
    lines = [f"{len(journeys)} journeys found, saved in {folder / 'book.json'}",
             "quotes checked on their page: " + _quote_counts(checks),
             f"backed by a quote found on its page: {_backed(journeys)} of {len(journeys)}"]
    if result is not None:
        why = result.stopped.split("; found ")[0]       # the estimate has its own line
        rounds = "1 round" if result.rounds == 1 else f"{result.rounds} rounds"
        lines.append(f"stopped after {rounds}: {why}")
        if result.estimate is not None:
            e = result.estimate
            lines.append(f"still missing, roughly: {max(0, round(e.estimated) - e.found)} "
                         f"(an estimate of about {e.estimated:.0f} in all, from how often "
                         f"each was found; a rough guide, not a count)")
        if result.cost_usd:
            lines.append(f"model cost: ${result.cost_usd:.2f} at API list prices" + (
                ", billed to your API key" if backend == API else
                " (what the calls would cost; on a Claude plan you pay the plan)"))
    else:
        lines.append("stopped at once (Ctrl-C, or the program was ended): every journey "
                     "found so far is kept")
        if backend == API:
            lines.append("model calls still in flight were not waited for; the API cannot "
                         "take them back, so they are billed")
    lines.append(f"read it: {_prog()} show {folder}")
    return "\n".join(lines)


# ---- journey-finder show FOLDER ---------------------------------------------------------

def show(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"{_prog()} show",
                                     description="Print a saved journey list in plain words.")
    parser.add_argument("folder", type=Path, metavar="FOLDER",
                        help="the folder holding book.json (or book.json itself)")
    args = parser.parse_args(argv)
    folder = args.folder.parent if args.folder.name == "book.json" else args.folder
    saved = read_book(AppSpace(folder))
    if saved is None:
        raise ConfigError(f"no journey list in {folder} (it would be {folder / 'book.json'})")
    try:
        Book.from_dict(saved)            # the check a run makes: says what is damaged
    except ConfigError as err:
        raise ConfigError(f"{folder / 'book.json'}: {err}") from err
    print(plain_words(saved))
    return 0


def plain_words(saved: dict[str, Any]) -> str:
    journeys = sorted(_live(saved), key=lambda j: (-j.importance, j.name))
    removed = len(saved.get("journeys", ())) - len(journeys)
    platform = str(saved.get("platform", ""))
    label = Platform(platform).label if platform in set(Platform) else platform
    head = f"{saved.get('app', '?')} on {label}: {len(journeys)} journeys"
    lines = [head + (f" ({removed} taken off the list)" if removed else "")]
    checks = Counter(e.checked for j in journeys for e in j.evidence if e.source)
    lines.append("quotes: " + _quote_counts(checks))
    lines.append(f"backed by a quote found on its page: {_backed(journeys)} of {len(journeys)}")
    for number, j in enumerate(journeys, 1):
        unbacked = "" if _is_backed(j) else "   [no quote found on its page yet]"
        lines += ["", f"{number:>2}. {j.name}   (importance {j.importance:.1f}){unbacked}",
                  f"    goal: {j.goal}"]
        if j.entry_point:
            lines.append(f"    starts at (a guess): {j.entry_point}")
        lines += [f"    {n}) {step}" for n, step in enumerate(j.steps, 1)]
        if j.needs_account:
            lines.append("    needs an account")
        lines += [f"    only when: {c.describe()}" for c in j.conditions]
        if j.seen_by:
            lines.append(f"    found by {len(j.seen_by)} search(es)")
        for e in j.evidence:
            if e.source:
                quote = f' "{e.quote}"' if e.quote else " (no quote)"
                lines.append(f"    - {e.source}{quote}: {CHECKED_WORDS[e.checked]}")
    return "\n".join(lines)


# ---- helpers ----------------------------------------------------------------------------

def _live(saved: dict[str, Any]) -> list[Journey]:
    journeys = [Journey.from_dict(j) for j in saved.get("journeys", ())]
    return [j for j in journeys if j.status.live]


def _is_backed(journey: Journey) -> bool:
    """At least one of its quotes was found, by code, on the page it cites."""
    return any(e.checked is Checked.FOUND for e in journey.evidence)


def _backed(journeys: list[Journey]) -> int:
    return sum(_is_backed(j) for j in journeys)


def _quote_counts(checks: Counter[Checked]) -> str:
    if not checks:
        return "none yet"
    order = (Checked.FOUND, Checked.NOT_FOUND, Checked.UNREACHABLE, Checked.BLOCKED,
             Checked.NOT_CHECKED)
    return ", ".join(f"{checks[c]} {CHECKED_WORDS[c]}" for c in order if checks[c])


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _seconds(text: str) -> float:
    value = float(text)
    if not value > 0:                    # also refuses "nan"
        raise argparse.ArgumentTypeError("must be more than 0")
    return value


def _show_progress() -> None:
    """Research says what each round found; show that on stderr."""
    log = logging.getLogger("journey_finder")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(f"{_prog()}: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


# a kill or a closed terminal: stop at once, as a second Ctrl-C does (a SIGKILL cannot be
# caught, so only it leaves calls running)
ENDING = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name))


class CtrlC:
    """The first Ctrl-C asks research to stop after the round it is in; a second stops at
    once. A kill (SIGTERM) or a closed terminal (SIGHUP) stops at once the same way.
    Stopping at once ends the model calls that can be ended (`on_second`: the plan
    backend's `claude` processes, which run in process groups of their own, so nothing
    else would end them) and waits for none: a call through the API cannot be ended, and
    the threads that wait for the calls do not hold the program open. Either way the list
    keeps every journey found, since it is saved as it grows."""

    def __init__(self, on_second: Callable[[], None] = lambda: None) -> None:
        self.asked = False
        self.ended_by = 0                        # the signal that stopped it at once, if any
        self._on_second = on_second
        self._before: dict[int, Any] = {}

    def __enter__(self) -> Self:
        if threading.current_thread() is threading.main_thread():
            self._before[signal.SIGINT] = signal.signal(signal.SIGINT, self._on_ctrl_c)
            for signum in ENDING:
                self._before[signum] = signal.signal(signum, self._on_end)
        return self

    def __exit__(self, kind: type[BaseException] | None, err: BaseException | None,
                 trace: TracebackType | None) -> None:
        for signum, before in self._before.items():
            signal.signal(signum, before)
        self._before.clear()

    def _on_end(self, signum: int, frame: FrameType | None) -> None:
        self.ended_by = signum
        self._on_second()
        raise KeyboardInterrupt

    def _on_ctrl_c(self, signum: int, frame: FrameType | None) -> None:
        if self.asked:
            self._on_second()
            raise KeyboardInterrupt
        self.asked = True
        print(f"{_prog()}: stopping after this round (Ctrl-C again to stop now); "
              "what was found is kept", file=sys.stderr)
