# mobile-journey-finder

[![ci](https://github.com/msr2604/mobile-journey-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/msr2604/mobile-journey-finder/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/msr2604/mobile-journey-finder/blob/main/LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://github.com/msr2604/mobile-journey-finder/blob/main/CONTRIBUTING.md)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25038397.svg)](https://doi.org/10.5281/zenodo.25038397)

🧭 **Name a mobile app. Get back what people actually do with it: a list of user journeys
that come with their sources, where each quote is checked on its page and the result of
that check is recorded per quote.**

The command is `journey-finder`. It reads what the public can read about an app (its
store listing, help centre, release notes, reviews) with a model, a few angles at a time,
until nothing new turns up. It needs no phone and never looks at the app's code. It is
free and open source, made by Mayuresh Raut.

![How it works: public pages about the app are read by a model in rounds of searches from different angles; each journey it proposes comes with a quote; code opens each page and checks the quote; the result is a journey list in book.json. Code hosts and translation sites are never read.](https://raw.githubusercontent.com/msr2604/mobile-journey-finder/main/docs/images/how-it-works.svg)

## Why

Before you test an app (by hand, with scripts, or with an AI agent), you need to know
what to test. "Save an article to read offline" is a journey; "tap the bookmark icon" is
one step of it. A good list of journeys is the to-do list of any test plan, and the
yardstick for "how much of what people do did we cover?".

Writing that list by hand is slow, and a model asked straight out will make some up. So
`journey-finder` makes the model show its work 🔍: it asks for a page and the exact words on
it for every journey, and plain code goes and looks.

## Quick start 🚀

You need Python 3.12+ on macOS or Linux and the [Claude Code](https://claude.com/claude-code)
CLI, signed in to your Claude plan (`claude auth login`).
Teams and CI can use an Anthropic API key instead: `pip install "mobile-journey-core[api]"`,
put the key in `ANTHROPIC_API_KEY`, and add `--backend api` (or set `JOURNEY_BACKEND=api`).
Every call is then billed to that key; "The api backend" below says what else differs.
Windows is not tested: Ctrl-C and ending a stuck call rely on POSIX process groups.

```bash
pip install mobile-journey-finder

cat > app.toml <<'EOF'
[[app]]
id = "wikipedia"
name = "Wikipedia"
android_package = "org.wikipedia"
EOF
journey-finder app.toml                   # Wikipedia, on Android
```

The repository's [`examples/app.toml`](https://github.com/msr2604/mobile-journey-finder/blob/main/examples/app.toml)
shows every field.

It prints what each round found, then a short summary:

```text
journey-finder: research round 1: 14 new journeys (14 in the list)
journey-finder: research round 2: 5 new journeys (19 in the list)
...
23 journeys found, saved in journeys/wikipedia/android/book.json
quotes checked on their page: 41 found on the page, 3 NOT found on the page, 2 page could not be read
backed by a quote found on its page: 22 of 23
stopped after 6 rounds: no new journey in 2 rounds in a row (612 s; rule: 2 rounds and 120 s)
still missing, roughly: 3 (an estimate of about 26 in all, from how often each was found; a rough guide, not a count)
model cost: $3.10 at API list prices (what the calls would cost; on a Claude plan you pay the plan)
read it: journey-finder show journeys/wikipedia/android
```

(The numbers above are an illustration; your run will differ.)

More ways to run it:

```bash
journey-finder apps.toml --app wikipedia --platform ios   # one app of several, on iOS
journey-finder examples/app.toml --out found/wiki         # choose the folder
journey-finder examples/app.toml --rounds 2               # a quick, shallow look
journey-finder examples/app.toml --json > list.json       # the list as JSON, with cost_usd
journey-finder show journeys/wikipedia/android            # read a list in plain words
```

⏹️ **Ctrl-C** stops after the round it is in, and keeps everything found so far (the list
is saved after every change). The searches in flight run in their own process group, so
Ctrl-C does not cut them short. Press it twice to stop at once: the program ends without
waiting, and the searches in flight are ended (on the api backend they cannot be ended:
they are left behind, and billed). Nothing already found is lost either way. Run it again
on the same folder and it carries on from that list.

It stops on its own when two rounds in a row bring nothing new (and two minutes have
passed since the last new journey), but not before every search angle was asked once; or
after 12 answered rounds.

Exit codes, for scripts: **0** finished; **2** bad input; **3** the model did not answer
or your Claude plan's limit was reached (run it again later: it carries on, with the
search angles it has not run yet); **130** stopped by Ctrl-C; **143** or **129** ended by
a kill or a closed terminal, which stop at once as a second Ctrl-C does.

## What goes in: `app.toml`

One or more `[[app]]` tables, in the catalog format of
[mobile-journey-core](https://github.com/msr2604/mobile-journey-core). This is
[`examples/app.toml`](https://github.com/msr2604/mobile-journey-finder/blob/main/examples/app.toml):

```toml
[[app]]
id = "wikipedia"                          # lower-case letters, digits and dashes
name = "Wikipedia"                        # what the model searches for
kind = "reference"
account = "optional"                      # none, optional or required
android_package = "org.wikipedia"         # at least one of these two
ios_bundle = "org.wikimedia.wikipedia"
android_repo = "wikimedia/apps-android-wikipedia"   # optional, and never read
ios_repo = "wikimedia/wikipedia-ios"
sites = ["wikipedia.org", "wikimedia.org", "mediawiki.org", "wikimediafoundation.org"]
```

Only `id`, `name` and one of `android_package` / `ios_bundle` are required. The same file
works for the other mobile-journey tools.

## What comes out: `book.json`

The folder (`--out`, by default `journeys/APP/PLATFORM/`) holds:

| File | What |
|---|---|
| `book.json` | the journey list, saved after every change |
| `events.jsonl` | every change to it, in order: who added what, and why |
| `research/` | every model reply as it came (searches, quote repairs, tidy-ups), a copy of each page whose quote was checked, and `untidied.json`: the journeys no tidy-up has answered for yet |

One journey from `book.json`, trimmed (fields left empty here are for tools that later
walk the journey in the app):

```json
{
 "app": "wikipedia",
 "platform": "android",
 "phase": "research done",
 "journeys": [
  {
   "id": "save-an-article-to-read-offline",
   "name": "Save an article to read offline",
   "goal": "Keep an article on the phone to read later without a connection",
   "entry_point": "the bookmark icon on an article",
   "steps": ["Open an article", "Tap the bookmark icon", "Choose a reading list",
             "Open \"Saved\" later to read it offline"],
   "importance": 0.9,
   "needs_account": false,
   "conditions": [],
   "evidence": [
    {"note": "help page on reading lists",
     "source": "https://example.org/help/reading-lists",
     "quote": "Saved articles are available offline",
     "checked": "found"}
   ],
   "seen_by": ["r1:everyday", "r1:first-party", "r2:newcomer"],
   "origin": "research",
   "status": "proposed"
  }
 ]
}
```

- `evidence[].checked` is what code found on the page: `found`, `not_found`,
  `unreachable` or `blocked`.
- `seen_by` lists the searches that found the journey. A journey found by many is easy to
  find; one found by a single search was nearly missed.
- `conditions` says what the journey is only available under, when a source says so: a
  region, an account type, a feature flag, hardware, a paid tier, a platform.
- With `--json`, the printed list also has `cost_usd`: what the run's model calls cost at
  API list prices (on a Claude plan you pay the plan, not this), or `null` for a run
  stopped at once.

## Use it from Python 🐍

```python
from pathlib import Path

from journey_core.catalog import Platform, read_catalog
from journey_finder import find_journeys

app = read_catalog(Path("examples/app.toml"))[0]
result = find_journeys(app, Platform.ANDROID, Path("found/wikipedia"), rounds=4)
print(result.journeys, "journeys;", result.stopped)
if result.estimate:
    print(f"about {result.estimate.estimated:.0f} in all")
```

`find_journeys` takes your own model too (`llm=`, anything with the `journey_core.llm.LLM`
shape) and your own page reader (`checker=`). For finer control, `Researcher` runs the
rounds on a journey list you already hold.

## How it stays honest ✅

- **Every journey is asked for a quote.** A source is a page and the exact words on it
  that support the journey. No words, no support. A journey whose quote is not found
  stays on the list and is marked so: the summary counts how many have a quote that was
  found, and `show` marks each one that has none.
- **Code checks every quote, not the model.** It opens the page (public addresses only,
  robots.txt respected, a size cap and timeouts), takes the text a reader actually sees
  (not scripts, comments or hidden elements) and looks for the words. A quote of fewer
  than three words never counts.
- **A quote not found gets one fair chance.** After each round the model is shown the
  page's own text nearest to it and may copy the right words or drop the citation. Code
  looks the new words up again and keeps them only if it finds them on the page.
- **It never reads the app's code.** Code hosts, their mirrors, translation sites and APK
  download sites are blocked from search and from page reads, so the list stays
  independent of the code (and can be used to judge tools that do read it).
- **It says how much it may have missed.** From how often each journey was found, it
  estimates how many there are in all (the Chao2 estimate, for "found by k of m
  searches"); when no journey was found twice it gives none. Read it as a rough guide:
  it relies on each search saying which listed journeys it saw again, and a search that
  leaves some out makes the estimate too high.
- **A web page cannot wipe the list.** One reply may take at most two journeys off it
  (named by id or by name) and bring at most two that need an account back; it may
  rewrite at most three (name, goal, steps, end, where it starts, what it needs first,
  conditions), add at most 40 and cite at most 60 pages, four for one journey. A journey
  found again under a listed name gives its sources, not its words. Every change is kept
  in `events.jsonl`.
- **Tidy-up merges duplicates, within limits.** A journey leaves the list only as the
  duplicate of one that stays (never of itself), and that one takes over its sources. For
  journeys an earlier tidy-up already went over, the limits above hold. The rest (the
  round's new ones: searches that run at once find the same task several times) it may
  merge more freely, but one journey takes in at most six others, and with four
  searches at once at least a fifth of them stay. In a first round that is the whole
  list, so a steered tidy-up could still take most of it; and a name that was removed is
  not added again. What is over a limit stays on the list and is logged.
- **"Found" means the words are on the page.** It does not mean the page is right, or that
  the app still works that way. Names of buttons and screens are hints until someone walks
  the journey in the app.
- **What "found" allows.** Pages reflow, so a quote may match loosely: most of its words
  in runs of four, in one place on the page. A loose match must keep the page's "not"s
  and numbers, so a quote that adds or drops a "not", or joins two places on a page, is
  not found; a change to another single word can still pass. A page with almost no text
  (one a script builds in the browser) counts as "could not be read", not "NOT found".

## One research round, step by step

```mermaid
sequenceDiagram
    autonumber
    participant F as journey-finder
    participant M as Model (Claude Code)
    participant W as Public web
    participant B as book.json
    F->>M: a few searches at once, each from its own angle, with the list so far
    M->>W: web search and page reads (code hosts blocked)
    W-->>M: pages
    M-->>F: changes to the list: add / update / remove, each with page + quote
    F->>B: apply them (at most 2 removals per reply)
    F->>W: open each cited page (code, not the model)
    W-->>F: page text
    F->>B: mark each quote found / not found / unreachable / blocked
    F->>M: quotes not found, with the page's nearest text
    M-->>F: the right words, or drop the citation
    F->>B: keep only words that are really on the page
    F->>M: tidy up: merge duplicates
    F->>B: merged
    Note over F: stop when 2 rounds in a row bring nothing new
```

## Good to know

- 🐢 A full run takes a while (each round is several model calls with web search) and
  uses your Claude plan, or with `--backend api` your API key. Use `--rounds 2` for a
  quick look. The summary says what the calls cost.
- It uses the standard library only, plus
  [mobile-journey-core](https://github.com/msr2604/mobile-journey-core) for the shared
  journey list, catalog and model interface.
- Cited pages are kept in `research/pages/` for 7 days, so a run soon after reuses them.
  A page past 2 MB is read only that far; a quote not in that part counts as "could not
  be read", never "not found".
- The model runs boxed in: no tools but web search and fetch. On the default backend it
  also gets none of your Claude settings, hooks or memory, and no API keys in its
  environment.
- Inside the package: [`src/journey_finder/README.md`](https://github.com/msr2604/mobile-journey-finder/blob/main/src/journey_finder/README.md).

## The api backend

`--backend api` calls the Anthropic API with your key instead of the `claude` command.
What differs from the default:

- **It is billed per call**, to the key's account, with no spending limit in this tool.
  The summary's "model cost" line is what the calls that answered cost, worked out at
  list prices.
- **A call in flight cannot be ended.** Ctrl-C twice (or a kill) ends the program at once,
  but the calls already sent run on at Anthropic and are billed.
- **None of the Claude Code isolation applies**, because Claude Code is not used: the key
  stays in this program's environment for the whole run. The search and fetch run on
  Anthropic's servers, not on your machine.
- **Copies of blocked sites are blocked by a fixed list** of archive, translation and
  reader services. The default backend reads each address and refuses any copy that names
  a blocked site, so it catches more.

The api backend is new: it is tested against a stand-in for the API and is not yet in
daily use.

## Similar tools

Others turn app reviews into features or user stories, or turn a written task into a test
script. `journey-finder` sits before those: it finds the tasks, from the maker's own pages
first, and checks its sources. See
[docs/SIMILAR.md](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/SIMILAR.md)
for a short comparison.

## 👋 Using it? Tell us

If mobile-journey-finder helped you, even once, please
[say so with this short form](https://github.com/msr2604/mobile-journey-finder/issues/new?template=using-this.yml).
It takes a minute. Knowing who uses it, and what for, decides what gets built next. Tick
the box and you are added to [ADOPTERS.md](https://github.com/msr2604/mobile-journey-finder/blob/main/ADOPTERS.md).

## 📚 How to cite

If it helps your work, please cite it. GitHub's **Cite this repository** button (on the
right of the repository page) gives the entry from
[CITATION.cff](https://github.com/msr2604/mobile-journey-finder/blob/main/CITATION.cff).

DOI (all versions): [10.5281/zenodo.25038397](https://doi.org/10.5281/zenodo.25038397).

Author: Mayuresh Raut ([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)).

## License

Apache-2.0. See [LICENSE](https://github.com/msr2604/mobile-journey-finder/blob/main/LICENSE)
and [NOTICE](https://github.com/msr2604/mobile-journey-finder/blob/main/NOTICE). App names
are the trademarks of their owners; this project is not affiliated with them.
