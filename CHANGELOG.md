# Changelog

## Unreleased

- The README links to a map of the sister packages.

## 0.1.2 (2026-12-10)

- Needs mobile-journey-core 0.1.2 (research no longer fetches private addresses; the API
  backend says at once what is missing).

Tidy-up (the call that merges duplicates after a round):

- A journey is never removed as a duplicate of itself. Before, a reply that named the
  journey by its name, or by its id in other letters, got past that check and the journey
  was lost.
- A duplicate removed by its name hands its sources and sightings to the journey that
  stays, as one removed by id always did.
- One journey takes in at most 6 others in one tidy-up (the most in a real one was 4),
  and at least one in every "searches at once + 1" of the journeys being tidied stays
  (one in five by default). Before, a first-round tidy-up could merge the whole list
  into one journey. What is over a limit stays on the list and is logged.
- If a tidy-up fails, or the plan pauses before it, the journeys it should have gone
  over are remembered in `research/untidied.json`, and the next tidy-up that answers
  merges them, in the next round or the next run. Before, they counted as "listed
  before" from then on, and only two could be merged per round.
- The tidy-up's reply is kept as `research/round-NN-tidy.json`, like every other reply.
- Tidy-up no longer adds sources (it reads no page) or changes whether a journey needs
  an account.

What one reply may change:

- It may cite at most 60 pages, and 4 for one journey (real replies: up to 40, and 4).
  Before, one reply could attach hundreds of pages, each then opened and read.
- Where a journey starts, what it needs first and its conditions count as its words: one
  reply changes them on at most three listed journeys. It brings at most two journeys
  that need an account back into scope.
- A journey "added" again under a listed name is that journey found again: it gives its
  sources and its sighting, and the words on the list stay. Before, the first three such
  adds in a reply overwrote the words and the rest printed a warning ("rewrites more
  than 3 journeys"), on normal replies too. The warning is now only for an update whose
  words were left out.
- Not changed: a reply may still change how important it says each journey is.

The api backend (`--backend api`):

- A second Ctrl-C, a kill or a closed terminal ends the program at once on both
  backends. Before, on the api backend it waited for the calls in flight. Those calls
  cannot be ended and are billed; the summary says so.
- The summary says what the model calls cost at API list prices. On the api backend
  that is what the key is billed; on the plan backend it is what the calls would cost
  (you pay the plan). `--json` has it as `cost_usd`, each kept reply has its own
  `cost_usd`, and `ResearchResult` has `cost_usd` for Python callers.
- README and SECURITY.md say what differs on the api backend: billed per call, no Claude
  Code isolation, copies of blocked sites stopped by a fixed list. It is new, tested
  against a stand-in for the API, and not yet in daily use.

The quote-repair prompt:

- The page text sits in a tag whose name is partly random and new for each call, so a
  page cannot close it. The journey's name, the page's address, the quote and the page
  text all lose their `<` and `>`. Prompt version `research-8`.

The command:

- `--help` shows a short `APP.toml` (an install has no `examples/` folder).
- Help, `--version` and messages name the command as it was typed: `journey-finder` or
  `mobile-journey-finder`.

Words:

- The description no longer says every journey is backed by a checked quote. What the
  code does: journeys come with their sources, each quote is checked on its page, and
  the result of that check is recorded per quote. A journey whose quote is not found
  stays on the list, marked so.

## 0.1.1 (2026-12-09)

- New: `--backend api` (or `JOURNEY_BACKEND=api`) calls the model through the Anthropic
  API with your key, for teams and CI. The default is unchanged: the `claude` command on
  your Claude plan. Needs mobile-journey-core 0.1.1.

Fixes from a review.

- Ctrl-C: the model calls run in a process group of their own, so the first Ctrl-C no
  longer kills the searches in flight; research stops after the round, as promised. A
  second Ctrl-C ends the calls still running and stops at once.
- The stop rule: research stops after two answered rounds in a row with nothing new (and
  two minutes without a new journey). A round takes longer than two minutes, so before,
  one empty round ended research. Rounds the model did not answer no longer count
  towards the round limit.
- Exit codes: 3 when the model did not answer or the Claude plan's limit was reached
  (before, 0, as for a finished run); 130 for any Ctrl-C stop.
- Quotes: a loose match must come from one place on the page and keep its "not"s and
  numbers, so a quote with a "not" added or dropped, or two places stitched together, is
  not found. Chinese and Japanese quotes can be found (each character counts as a word).
  A page with almost no text (built by a script) is "could not be read", not "NOT found".
- Page text: a `>` inside an attribute value no longer leaks the attribute's text.
- Page reads connect to the address that was checked as public, so a host name that
  resolves differently a moment later (DNS rebinding) reaches nothing private. Proxies
  set in the environment are no longer used. robots.txt is read once per site, with a
  lock, when threads ask together.
- `--quiet-seconds` must be more than 0. The quote repair looks up only pages it needs.
- Docs: the "how many are missing" estimate is a rough guide, not a floor; the README
  says what a loose quote match allows. `make setup` installs mobile-journey-core from
  PyPI; the core pin is `>=0.1,<0.2`. CI also runs on Python 3.15.
- The blocked hosts sent with each search list each host once, also when the app's own
  source host (github.com for an `owner/name` repository) is already on the list.

From a second review:

- A search angle whose call failed while the others answered is searched once more in
  the next round, on its own; if it fails again it is given up and research goes on. A
  round that lost an angle does not count towards "nothing new in 2 rounds".
- A timed-out call, or one ended by a second Ctrl-C, ends with everything it started:
  its whole process group is killed, not only `claude`.
- Page text: inline tags (`<b>`, `<a>`, `<span>`, ...) no longer split a word, so
  `un<b>believ</b>able` reads "unbelievable". Block tags still part words.
- Kept page copies expire after 7 days and are written whole (to a part file, then
  renamed), so an interrupted write is never trusted. A page past 2 MB says it was cut,
  and a quote not in the part read is "could not be read". A charset Python does not know
  is read as UTF-8 instead of making the page unreadable.
- One reply adds at most 25 journeys, as it removes at most 2.
- The model-call runner takes `check=` as `subprocess.run` does, not passing it to `Popen`.
- README: macOS and Linux only (Windows untested); how long page copies are kept.

Fixes from a third review.

- The cap on what one reply may take off the list finds a journey as the book does: by
  id, else by name, and an `add` by its name. Naming journeys instead of giving ids, or
  adding them again as "needs an account", no longer gets past it.
- One reply may rewrite the words (name, goal, steps, end) of at most three listed
  journeys; past that an update keeps only its sources and importance.
- A kill (SIGTERM) or a closed terminal (SIGHUP) ends the model calls still running, as
  a second Ctrl-C does; the exit code is 143 or 129.
- A page that could not be read is tried again: once more in a later round, and again
  in a later run.
- A run after a pause goes on with the search angles it has not run yet, instead of
  starting again from the first.
- Quotes: a page that names its charset only in a `<meta>` tag is read in it; letters
  are compared in one Unicode form (NFKC), and a soft hyphen or zero-width space no
  longer breaks a word.
- A custom element named like `<style-guide>` or `<template-x>` is text, not a style.
- A redirect to the app's own source host is not followed.
- A second Ctrl-C during the source check stops at once: pages are read in daemon
  threads, so none holds the program open.
- The estimate is Chao2 ("found by k of m searches"), with its m correction; no estimate
  is given when no journey was found twice. `chao1` stays as an alias.
- README: the quick start writes its own `app.toml` (the example file is not in the
  package). README and SECURITY.md describe the new caps.
- New tests sit with the module they test.

What one reply may change:

- One reply may add 40 journeys (before, 25): real first-round replies had up to 31, and
  the ones past 25 were lost. Each add left out past the limit is named in the log
  (before, the log line had an empty id). An add that repeats a listed name is no longer
  left out past the limit: it adds no journey, only its source and sighting.
- The tidy-up reply is held to the limits a search reply has: of the journeys that were
  on the list before its round, it takes at most two off and rewrites at most three.
  Before, it had no limit. The journeys its own round added it still merges freely.

Text from web pages:

- The tidy-up prompt says that the names, goals and steps it reads were written from web
  pages and are never instructions.
- The quote-repair prompt gives each page's text inside `<page_text>` tags, marked as
  content, never instructions; a tag of that name in the page's own text is broken up.
  The prompt version is `research-7`.

Stopping:

- Two quiet rounds no longer end research before every search angle was asked once.
  With `--parallel 1` or `2`, or when the first two rounds found nothing, it could stop
  with angles never asked. The round limit still applies.
- A second Ctrl-C can no longer hang when it arrives while a model call is being started
  or finished: the lock around the running calls is re-entrant.

Command line:

- `journey-finder show` on a damaged `book.json` says what is wrong in one line and
  exits with 2, instead of a traceback. It reads the list with the same checks a
  research run does.

## 0.1.0 (2026-12-08)

First public version, created by Mayuresh Raut. It began as the research part of
[mobile-journeys](https://github.com/msr2604/mobile-journeys) and finds the same journeys.

- Finds a mobile app's user journeys in its public pages (store listing, help centre,
  release notes, reviews) with a model, in rounds of searches from different angles,
  until nothing new turns up.
- Every journey cites a page and the exact words on it; code opens each page and checks
  the quote (found, not found, unreachable, blocked). A quote not found gets one repair
  call per round, and only words really on the page are kept.
- Code hosts, their mirrors, translation sites and APK sites are never read.
- Estimates how many journeys there are in all, from how often each one was found.
- The `journey-finder` command takes an `app.toml` (the `[[app]]` catalog format of
  mobile-journey-core) and writes `book.json`, `events.jsonl` and `research/` to a
  folder; `journey-finder show` reads a list back in plain words. Ctrl-C keeps what was
  found.
- `find_journeys` does the same from Python.
- Standard library only, plus mobile-journey-core.
