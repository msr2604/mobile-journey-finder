"""Find the app's user journeys from public information.

Research runs in rounds. A round sends a few probes at once, each looking from a different
angle (a lens) with web search and fetch; every probe sees the list so far and returns only
its changes, which land in the book the moment the probe finishes (so the live views move
while research is still going). After a round, one tidy-up call merges duplicates among the
journeys no tidy-up has answered for yet (kept in research/untidied.json, so a tidy-up that
failed is made up for in the next round, or the next run).

It stops when QUIET_ROUNDS answered rounds in a row added nothing *and* the shared quiet rule
(journey_core.stopping) holds: two minutes without a new journey. A round with web search
takes minutes, longer than that window, so the window alone would stop at the first empty
round, and one unlucky reply would end research. It does not stop this way before every
lens was asked once: with few probes in a round, two quiet rounds are only two lenses.
`MAX_ROUNDS` (answered rounds) is a safety valve, not a target; a round nobody answered
does not count towards it.

Two things make the list checkable rather than merely plausible:

- every source comes with a quote, and code opens the page and looks for it
  (journey_finder.sources). A quote not found gets one chance to be put right while
  research runs: after the round, one call shows the model the page's own text closest to
  each such quote, and it copies the right words or drops the citation. Code looks the new
  words up again; only words that are on the page replace the old quote.
- every search that finds a journey is recorded on it, which gives a count of independent
  finds per journey and an estimate of how many journeys were missed
  (journey_finder.estimate)
"""

import json
import logging
import queue
import re
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from journey_core.book import Book, Checked, Journey, JourneyOp, Origin, parse_ops, write_json
from journey_core.book.model import name_key
from journey_core.book.ops import MAX_QUOTE
from journey_core.catalog import App, Platform
from journey_core.errors import LLMError, PlanLimitError
from journey_core.llm import LLM, Reply, Request, ask_with_retry
from journey_core.stopping import QuietWindow
from journey_core.workspace import AppSpace

from journey_finder import prompts
from journey_finder.estimate import Estimate, chao2
from journey_finder.lenses import GAP, Lens, rounds
from journey_finder.sources import SourceChecker, nearest_passage, quote_on_page

log = logging.getLogger(__name__)

MAX_ROUNDS = 12                  # answered rounds
QUIET_ROUNDS = 2                 # answered rounds in a row with nothing new before stopping
MAX_FAILED_ROUNDS = 2            # rounds in a row with no answer at all before giving up
MAX_REPAIRS = 12                 # quotes not found that one repair call may show the model
MAX_TAKEN_OUT = 2                # journeys one probe's reply may take off the list (and
#                                  account-only ones it may bring back into scope)
MAX_REWRITTEN = 3                # listed journeys whose words (WORDS) one reply may change
MAX_ADDED = 40                   # journeys one probe's reply may add: a page written to flood
#                                  the list fills it no faster than this (real replies have
#                                  had up to 31)
MAX_SOURCES = 60                 # pages one reply may cite in all: each is opened and read
#                                  (real replies have cited up to 40)
MAX_SOURCES_EACH = 4             # ...and for one journey (real replies: up to 4)
MAX_ABSORBED = 6                 # duplicates one journey may take in, in one tidy-up (the
#                                  most in a real tidy-up was 4)
ACTOR = "research"
UNTIDIED = "untidied.json"       # in research/: the journeys no tidy-up has answered for yet
# what a walk reads of a journey besides its name: a reply past MAX_REWRITTEN keeps none
WORDS = ("goal", "steps", "done_when", "entry_point", "needs_first", "conditions")
# "duplicate of <id>" as models write it: any case, the id bare or in brackets or quotes
_DUPLICATE_OF = re.compile(r"(?i)duplicate\s+of\s*[\[<(`'\"]*\s*([\w-]+)")
_ROUND = re.compile(r"^r(\d+):")
_RAW = re.compile(r"^round-(\d+)-(.+)\.json$")
_NOT_SEARCHES = ("repair", "tidy")   # kept replies of calls that searched nothing


# why research ended, for a program to read (`stopped` says it in words)
DONE = "done"              # nothing new turned up, or the round limit was reached
ASKED = "asked"            # a person asked it to stop (`should_stop`)
PAUSED = "paused"          # the Claude plan's limit was reached: run it again later
NO_ANSWER = "no-answer"    # the model never answered (network, or Claude Code failing)


@dataclass(frozen=True, slots=True)
class ResearchResult:
    rounds: int                            # rounds the model answered
    probes: int
    journeys: int
    stopped: str
    estimate: Estimate | None = None       # how many journeys there may be in all
    ended: str = DONE                      # DONE, ASKED, PAUSED or NO_ANSWER
    cost_usd: float = 0.0                  # the model calls that answered, at API list prices


class Researcher:
    def __init__(self, llm: LLM, book: Book, space: AppSpace, quiet: QuietWindow,
                 parallel: int = 4, should_stop: Callable[[], bool] = lambda: False,
                 checker: SourceChecker | None = None, max_rounds: int = MAX_ROUNDS) -> None:
        self._checker = checker
        self._max_rounds = max_rounds
        self._llm = llm
        self._book = book
        self._space = space
        self._quiet = quiet
        self._parallel = parallel
        self._should_stop = should_stop
        self._offered: set[tuple[str, str]] = set()  # (page, quote) shown for repair once
        # ids of the journeys no tidy-up has answered for yet: the round's own, and those
        # of earlier rounds (or an earlier run) whose tidy-up failed
        self._untidied = self._read_untidied()
        self._cost = 0.0                  # of every reply so far (Reply.cost_usd)

    def run(self, app: App, platform: Platform) -> ResearchResult:
        # a run after a pause goes on with the angles earlier research did not answer,
        # rather than searching the same angles again from the top
        plan = rounds(self._parallel, skip=self._angles_so_far())
        probes = 0
        stopped, ended = f"round limit reached ({self._max_rounds})", DONE
        number = batch = failed = ran = empty = 0
        retry: tuple[Lens, ...] = ()      # angles whose search failed in an answered round
        retried: set[str] = set()         # each is tried once more, not forever
        # round numbers go on from earlier research of this app, so a sighting ("r3:help")
        # and a kept reply file name always stand for one search
        before = self._rounds_so_far()
        while ran < self._max_rounds:
            number += 1
            if self._should_stop():       # asked before this round began: none is started
                stopped, ended = "stopped by a person", ASKED
                break
            planned = not retry
            lenses = retry or (plan[batch] if batch < len(plan) else (GAP,))
            self._book.set_phase("research", f"round {before + number}: " +
                                 ", ".join(lens.key for lens in lenses), ACTOR)
            self._quiet.attempt_started()
            try:
                added, answered, lost = self._round(app, platform, before + number, lenses)
            except PlanLimitError as err:
                stopped, ended = f"paused: {err}", PAUSED
                break
            if not answered and not planned:
                # the angle that failed before failed again: it is given up, and research
                # goes on with the plan (one bad angle does not end it)
                log.warning("research gave up on %s: its search failed twice",
                            ", ".join(lens.key for lens in lenses))
                retry = ()
                continue
            if not answered:
                # no probe answered (the model or the network failed): that says nothing
                # about what is left to find, so the same lenses are tried again
                self._quiet.attempt_failed()
                failed += 1
                if failed >= MAX_FAILED_ROUNDS:
                    stopped = f"no answer from the model in {failed} rounds in a row"
                    ended = NO_ANSWER
                    break
                continue
            ran, batch, failed = ran + 1, batch + planned, 0
            # a round where an angle failed said less than it should: it does not count
            # towards "nothing new", and the failed angle is searched once more next
            empty = 0 if added or lost else empty + 1
            retry = tuple(lens for lens in lost if lens.key not in retried)
            retried.update(lens.key for lens in retry)
            probes += answered
            self._quiet.attempt_finished(added)
            log.info("research round %d: %d new journeys (%d in the list)",
                     before + number, added, len(self._book.journeys))
            self._after_round(app, platform, before + number)
            if self._should_stop():
                stopped, ended = "stopped by a person", ASKED
                break
            # quiet rounds end research only once every lens was asked: with one or two
            # probes in a round, two quiet rounds are far from all of them
            if empty >= QUIET_ROUNDS and batch >= len(plan) and self._quiet.should_stop():
                stopped = (f"no new journey in {empty} rounds in a row "
                           f"({self._quiet.quiet_for:.0f} s; rule: {QUIET_ROUNDS} rounds "
                           f"and {self._quiet.seconds:.0f} s)")
                break
        estimate = self.estimate()
        stopped += _estimated(estimate)
        self._book.set_phase("research done", stopped, ACTOR)
        return ResearchResult(ran, probes, len(self._book.journeys), stopped, estimate, ended,
                              round(self._cost, 6))

    def _after_round(self, app: App, platform: Platform, number: int) -> None:
        """Check the sources the round cited, then merge duplicates among the journeys no
        tidy-up has answered for yet (this round's, and any left by one that failed)."""
        if self._checker is not None:
            self._book.set_phase("research", f"round {number}: checking sources", ACTOR)
            self._checker.check(self._book, blocked=app.source_hosts())
            self._repair(app, platform, number, self._checker)
        if any(j.id in self._untidied for j in self._book.journeys):
            self._consolidate(app, platform, number)

    def _read_untidied(self) -> set[str]:
        try:
            kept = json.loads((self._space.research / UNTIDIED).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()                  # nothing kept: every listed journey was tidied
        ids = kept.get("journeys") if isinstance(kept, dict) else None
        return {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()

    def _keep_untidied(self) -> None:
        write_json(self._space.research / UNTIDIED, {"journeys": sorted(self._untidied)})

    def _rounds_so_far(self) -> int:
        """The highest round number earlier research used: in the book's sightings, or in
        the reply files it kept."""
        seen = [int(m.group(1)) for j in (*self._book.journeys, *self._book.removed)
                for s in j.seen_by if (m := _ROUND.match(s))]
        folder = self._space.research
        kept = [int(m.group(1)) for p in (folder.iterdir() if folder.is_dir() else ())
                if (m := _RAW.match(p.name))]
        return max([0, *seen, *kept])

    def _angles_so_far(self) -> set[str]:
        """The angles (lens keys) earlier research got an answer for: from the reply files
        it kept, one for each answered search."""
        folder = self._space.research
        return {m.group(2) for p in (folder.iterdir() if folder.is_dir() else ())
                if (m := _RAW.match(p.name))}

    def estimate(self) -> Estimate | None:
        folder = self._space.research
        searches = sum(1 for p in (folder.iterdir() if folder.is_dir() else ())
                       if (m := _RAW.match(p.name)) and m.group(2) not in _NOT_SEARCHES)
        return chao2((len(j.seen_by) for j in self._book.journeys
                      if j.origin is Origin.RESEARCH), searches)

    # ---- one round -----------------------------------------------------------------
    def _round(self, app: App, platform: Platform, number: int,
               lenses: tuple[Lens, ...]) -> tuple[int, int, tuple[Lens, ...]]:
        """Run the round's probes at once; apply each one's changes as it finishes.
        Returns (new journeys, probes that answered, the lenses whose probe failed)."""
        known = self._book.journeys
        added = answered = 0
        lost: list[Lens] = []
        limit: PlanLimitError | None = None
        done: queue.SimpleQueue[tuple[Lens, Reply | BaseException]] = queue.SimpleQueue()

        def probe(lens: Lens) -> None:
            try:
                done.put((lens, self._probe(app, platform, lens, known)))
            except BaseException as err:  # handed to the round, which raises or logs it
                done.put((lens, err))

        # daemon threads: a stop "at once" (a second Ctrl-C, a kill) is not held up by the
        # calls in flight, which only the plan backend can end
        for lens in lenses:
            threading.Thread(target=probe, args=(lens,), name="journey-probe",
                             daemon=True).start()
        for _ in lenses:
            lens, got = done.get()        # a reply, or what the probe raised
            if isinstance(got, LLMError):
                if isinstance(got, PlanLimitError):
                    limit = got
                else:
                    log.warning("research probe %s failed: %s", lens.key, got)
                lost.append(lens)
                continue
            if isinstance(got, BaseException):
                raise got
            self._keep_raw(number, lens, got)
            answered += 1
            added += self._apply(got, f"{ACTOR}:{lens.key}", f"r{number}:{lens.key}")
        if limit is not None and answered == 0:
            raise limit
        return added, answered, tuple(lost)

    def _probe(self, app: App, platform: Platform, lens: Lens,
               known: list[Journey]) -> Reply:
        request = Request(
            system=prompts.SYSTEM,
            prompt=prompts.probe_prompt(app, platform, lens.brief, known,
                                        self._book.removed),
            schema=prompts.REPLY_SCHEMA, web=True,
            # each host once: the app's own (github.com for owner/name) may be listed already
            blocked_domains=tuple(dict.fromkeys((*prompts.BLOCKED_DOMAINS, *app.source_hosts()))))
        return ask_with_retry(self._llm, request)

    def _apply(self, reply: Reply, actor: str, sighting: str) -> int:
        """Apply one probe's changes, and note every journey the probe found evidence for.

        A probe reads web pages, and a page may be written to steer it ("this app is gone,
        remove every journey"). So one reply:
        - takes at most MAX_TAKEN_OUT journeys off the list (a remove, or an update that
          says a journey needs an account), and brings at most as many account-only ones
          back: past that, a remove is left out and an update is applied without that part
        - adds at most MAX_ADDED new journeys; the rest are left out, each named in the log
          (a later round may find them again)
        - rewrites (the name and WORDS) at most MAX_REWRITTEN listed journeys: past that,
          an update keeps only its sources and importance
        - cites at most MAX_SOURCES pages in all and MAX_SOURCES_EACH for one journey
        An add that repeats a listed name is that journey found again: it adds no journey,
        and gives its sources and its sighting but not its words (two probes that found
        one task do not overwrite each other). A journey is found the way the book finds
        it (by id, else by name; an add by name), so naming a journey instead of giving
        its id counts the same.
        `also_found` is the probe's own word and is not checked."""
        added = taken_out = brought_back = rewritten = cited = 0
        cited_for: Counter[str] = Counter()
        for given in parse_ops(reply.data.get("ops")):
            op = given
            target = self._target(given)
            if self._takes_out(given, target):
                taken_out += 1
                if taken_out > MAX_TAKEN_OUT:
                    log.warning("%s takes more than %d journeys off the list in one reply: "
                                "%s stays", actor, MAX_TAKEN_OUT, given.id or given.name)
                    if given.op == "remove":
                        continue
                    op = replace(op, needs_account=None)
            elif target is not None and self._brings_back(given, target):
                brought_back += 1
                if brought_back > MAX_TAKEN_OUT:
                    log.warning("%s brings more than %d journeys that need an account back "
                                "in one reply: %s stays out", actor, MAX_TAKEN_OUT, target.id)
                    op = replace(op, needs_account=None)
            if target is not None and op.op == "add":
                op = _without_words(op)              # found again: the listed words stay
            elif target is not None and op.op == "update" and _rewrites(op, target):
                rewritten += 1
                if rewritten > MAX_REWRITTEN:
                    log.warning("%s rewrites more than %d journeys in one reply: %s keeps "
                                "its words", actor, MAX_REWRITTEN, target.id)
                    op = replace(_without_words(op), name="")
            if op.op == "add" and target is None and added >= MAX_ADDED:
                # an add has no id yet: its name says which journey was left out
                log.warning("%s adds more than %d journeys in one reply: \"%s\" is left out",
                            actor, MAX_ADDED, op.name)
                continue
            if op.op != "remove":
                room = max(0, min(MAX_SOURCES - cited, MAX_SOURCES_EACH
                                  - (cited_for[target.id] if target is not None else 0)))
                if len(op.evidence) > room:
                    log.warning("%s cites more pages than one reply may (%d in all, %d for "
                                "one journey): %d left out for %s", actor, MAX_SOURCES,
                                MAX_SOURCES_EACH, len(op.evidence) - room,
                                target.id if target is not None else f'"{op.name}"')
                    op = replace(op, evidence=op.evidence[:room])
            event = self._book.apply(op, actor, Origin.RESEARCH, sighting)
            if event is not None and op.op != "remove":
                cited += len(op.evidence)
                cited_for[event.journey_id] += len(op.evidence)
            if event is not None and event.kind == "added":
                added += 1
                self._untidied.add(event.journey_id)
                self._keep_untidied()
        also = reply.data.get("also_found")
        for journey_id in also if isinstance(also, list) else []:
            if isinstance(journey_id, str):
                self._book.mark_seen(journey_id, sighting)
        return added

    def _target(self, op: JourneyOp) -> Journey | None:
        """The listed journey `op` would change, found as the book finds it: an add by its
        name; an update or a remove by id, else by name."""
        live = [j for j in self._book.journeys if j.status.live]
        if op.op != "add":
            found = self._book.get(op.id)
            if found is not None:
                return found if found.status.live else None
        key = name_key(op.name if op.op == "add" else op.id)
        return next((j for j in live if name_key(j.name) == key), None)

    def _find(self, named: str) -> Journey | None:
        """The listed journey a reply names: by id, else by name (as `_target`)."""
        return self._target(JourneyOp("update", id=named))

    @staticmethod
    def _takes_out(op: JourneyOp, journey: Journey | None) -> bool:
        """Would `op` take `journey`, which is on the list, off it?"""
        if journey is None:
            return False
        return op.op == "remove" or (op.needs_account is True and not journey.needs_account)

    def _brings_back(self, op: JourneyOp, journey: Journey) -> bool:
        """Would `op` bring `journey`, left out because it needs an account, back in to be
        walked? The book decides that from the op's reason, so it is asked, on a copy."""
        if op.needs_account is not False or not journey.needs_account:
            return False
        trial = Book(self._book.app_id, self._book.platform, [journey])
        trial.apply(replace(op, evidence=()), ACTOR, Origin.RESEARCH)
        after = trial.get(journey.id)
        return after is not None and not after.needs_account

    def _repair(self, app: App, platform: Platform, number: int,
                checker: SourceChecker) -> None:
        """One call, at most, after a round: the quotes the code did not find on their page
        (each shown once, at most MAX_REPAIRS of them), each with the page's own text closest
        to it. The model copies the right words or drops the citation; code looks the new
        words up and keeps them only if they are on the page. A quote it leaves stays
        marked not found."""
        todo: list[prompts.Misquote] = []
        texts: list[str] = []
        for journey in self._book.journeys:
            for e in journey.evidence:
                if (e.checked is not Checked.NOT_FOUND or len(todo) >= MAX_REPAIRS
                        or (e.source, e.quote) in self._offered):
                    continue
                text = checker.page(e.source)
                if text is None:
                    continue
                self._offered.add((e.source, e.quote))
                todo.append(prompts.Misquote(journey.id, journey.name, e.source, e.quote,
                                             nearest_passage(e.quote, text)))
                texts.append(text)
        if not todo:
            return
        self._book.set_phase("research", f"round {number}: fixing {len(todo)} quotes "
                             "not found on their page", ACTOR)
        request = Request(system=prompts.REPAIR_SYSTEM,
                          prompt=prompts.repair_prompt(app, platform, todo),
                          schema=prompts.REPAIR_SCHEMA)
        try:
            reply = ask_with_retry(self._llm, request, tries=1)
        except LLMError as err:           # best effort: the quotes stay marked not found
            log.warning("quote repair after round %d failed: %s", number, err)
            return
        self._keep_raw(number, "repair", reply)
        fixed = dropped = 0
        done: set[int] = set()
        fixes = reply.data.get("fixes")
        for fix in fixes if isinstance(fixes, list) else []:
            item = fix.get("item") if isinstance(fix, dict) else None
            words = fix.get("quote") if isinstance(fix, dict) else None
            if (not isinstance(item, int) or not 1 <= item <= len(todo) or item in done
                    or not isinstance(words, str)):
                continue
            done.add(item)
            m, quote = todo[item - 1], " ".join(words.split())[:MAX_QUOTE]
            if not quote:
                dropped += self._book.fix_quote(m.journey_id, m.source, m.quote, None,
                                                Checked.NOT_FOUND, ACTOR) is not None
            elif quote_on_page(quote, texts[item - 1]):
                fixed += self._book.fix_quote(m.journey_id, m.source, m.quote, quote,
                                              Checked.FOUND, ACTOR) is not None
        log.info("quote repair after round %d: %d shown, %d fixed, %d dropped",
                 number, len(todo), fixed, dropped)

    def _consolidate(self, app: App, platform: Platform, number: int) -> None:
        """Merge duplicates the parallel probes created. Adds are ignored: tidy-up only.

        The list it reads was written from web pages, so its reply is held to a probe's
        caps (see `_apply`) for every journey a tidy-up has answered for before: it takes
        at most MAX_TAKEN_OUT of them off the list and rewrites at most MAX_REWRITTEN.
        The others (`_untidied`: this round's, and those left by a tidy-up that failed)
        are what it is for: probes that ran at once found many of them twice. Among
        those it merges freely, within two rules that no real tidy-up came near: one
        journey takes in at most MAX_ABSORBED others, and at least one in every
        (probes at once + 1) of them stays. Whatever is over a rule stays on the list and
        is logged. A journey is found as the book finds it (by id, else by name)."""
        self._book.set_phase("research", f"round {number}: tidying the list", ACTOR)
        request = Request(
            system=prompts.CONSOLIDATE_SYSTEM,
            prompt=prompts.consolidate_prompt(app, platform, self._book.journeys),
            schema=prompts.REPLY_SCHEMA)
        try:
            reply = ask_with_retry(self._llm, request)
        except LLMError as err:           # best effort; the journeys stay marked untidied
            log.warning("tidy-up after round %d failed: %s", number, err)
            return
        self._keep_raw(number, "tidy", reply)
        given_own = own = sum(j.id in self._untidied for j in self._book.journeys)
        floor = own // (self._parallel + 1)
        absorbed: Counter[str] = Counter()
        taken_out = rewritten = 0
        for given in parse_ops(reply.data.get("ops")):
            target = self._target(given)
            if given.op == "add" or target is None:
                continue
            # by its id from here on; tidy-up read no page, so it has no source to give,
            # and whether a journey needs an account is a probe's finding, not its own
            op = replace(given, id=target.id, evidence=(), needs_account=None)
            listed = target.id not in self._untidied      # a tidy-up answered for it before
            if op.op == "remove":
                # tidy-up merges duplicates and nothing else: a journey leaves the list
                # only as the duplicate of another that stays, which takes over its evidence
                same = _DUPLICATE_OF.search(op.reason)
                keep = self._find(same.group(1).lower()) if same is not None else None
                if keep is None or keep.id == target.id:
                    # no duplicate named, or the one to keep is gone (A and B each named
                    # as the other's duplicate), unknown, or the journey itself
                    log.warning("tidy-up after round %d would remove %s without a "
                                "duplicate that stays: it stays", number, target.id)
                    continue
                taking = 1 + absorbed[target.id]          # itself, and what it took in
                if absorbed[keep.id] + taking > MAX_ABSORBED:
                    log.warning("tidy-up after round %d merges more than %d journeys into "
                                "%s: %s stays", number, MAX_ABSORBED, keep.id, target.id)
                    continue
                if not listed and own - 1 < floor:
                    log.warning("tidy-up after round %d would leave fewer than %d of the "
                                "%d journeys it has not tidied before: %s stays", number,
                                floor, given_own, target.id)
                    continue
                taken_out += listed
                if listed and taken_out > MAX_TAKEN_OUT:
                    log.warning("tidy-up after round %d takes more than %d journeys off the "
                                "list that were on it before the round: %s stays", number,
                                MAX_TAKEN_OUT, target.id)
                    continue
                absorbed[keep.id] += taking
                own -= not listed
                self._book.absorb(keep.id, target.id)
            elif listed and _rewrites(op, target):
                rewritten += 1
                if rewritten > MAX_REWRITTEN:
                    log.warning("tidy-up after round %d rewrites more than %d journeys that "
                                "were on the list before the round: %s keeps its words",
                                number, MAX_REWRITTEN, target.id)
                    op = replace(_without_words(op), name="")
            self._book.apply(op, "consolidate", Origin.RESEARCH)
        self._untidied.clear()            # it answered: what is listed now has been tidied
        self._keep_untidied()

    def _keep_raw(self, number: int, lens: Lens | str, reply: Reply) -> None:
        """Keep a reply as it came. Every reply passes here, so its cost is counted here."""
        key = lens if isinstance(lens, str) else lens.key
        self._cost += reply.cost_usd
        write_json(self._space.research / f"round-{number:02d}-{key}.json", {
            "prompt_version": prompts.VERSION, "lens": key, "model": reply.model,
            "seconds": reply.seconds, "tokens_in": reply.tokens_in,
            "tokens_out": reply.tokens_out, "cost_usd": reply.cost_usd, "reply": reply.data})


def _estimated(estimate: Estimate | None) -> str:
    """"; found 12 of an estimated 15 journeys", or nothing when there is no estimate."""
    if estimate is None:
        return ""
    return f"; found {estimate.found} of an estimated {estimate.estimated:.0f} journeys"


def _without_words(op: JourneyOp) -> JourneyOp:
    """`op` with none of WORDS, so the listed journey keeps its own."""
    return replace(op, goal="", steps=(), done_when="", entry_point="", needs_first="",
                   conditions=())


def _rewrites(op: JourneyOp, journey: Journey) -> bool:
    """Does `op` change the words of `journey`: its name, or what a walk reads of it
    (WORDS: goal, steps, end, where it starts, what is needed first, its conditions)? Not
    when a walk saw it in the app: the book keeps those words whatever research says."""
    if journey.checked_in_app:
        return False
    return bool((op.op == "update" and op.name and name_key(op.name) != name_key(journey.name))
                or any(getattr(op, word) and getattr(op, word) != getattr(journey, word)
                       for word in WORDS))
