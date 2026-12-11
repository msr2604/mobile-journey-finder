# 🚀 Using the command

## 🔧 Flags

From `journey-finder --help`:

| Flag | What it does | Default |
|---|---|---|
| `APP.toml` | one or more `[[app]]` tables | (needed) |
| `--app ID` | which app in the file | needed when the file holds more than one |
| `--platform {android,ios}` | which store app | android if there is an `android_package`, else ios |
| `--out FOLDER` | where the list is kept | `journeys/APP-ID/PLATFORM` |
| `--rounds N` | most research rounds | 12 |
| `--parallel N` | searches at once in a round | 4 |
| `--quiet-seconds S` | stop after this long with nothing new | 120 |
| `--model MODEL` | Claude model | `claude-opus-5-5` |
| `--backend {plan,api}` | how the model is called | `JOURNEY_BACKEND`, else `plan` |
| `--effort EFFORT` | model effort | `high` |
| `--json` | print the list as JSON, with `cost_usd`; the summary goes to stderr | off |

```bash
journey-finder apps.toml --app wikipedia --platform ios   # one app of several, on iOS
journey-finder app.toml --rounds 2                        # a quick, shallow look
journey-finder app.toml --json > list.json                # the list as JSON
```

## 📖 Read a list

`journey-finder show FOLDER` prints a saved list in plain words. Real output from the
offline run in the README, cut short:

```text
wikipedia on Android: 2 journeys
quotes: 1 found on the page, 1 NOT found on the page
backed by a quote found on its page: 1 of 2

 1. Save an article for later   (importance 0.9)
    goal: wants to save an article for later
    1) open an article
    2) tap the bookmark icon
    found by 4 search(es)
    - https://example.org/help/reading-lists "save an article for later": found on the page
```

## ⏹️ Stopping

| You do | It does |
|---|---|
| Ctrl-C once | finishes the round it is in, then stops (exit 130) |
| Ctrl-C twice, a kill, or closing the terminal | stops at once and ends the `claude` calls in flight (exit 130, 143 or 129) |
| run it again on the same folder | carries on from the saved list |

The list is saved after every change. Exit code 3 means no model answer, or your plan's
limit: run it again later.

## 💳 The api backend

`--backend api` uses `ANTHROPIC_API_KEY` and needs `pip install "mobile-journey-core[api]"`.
Every call is billed to the key, with no spending limit here. A call already sent cannot
be ended. It has not yet been run against the real API, only a stand-in. See
[safety.md](safety.md).

Windows is not tested: Ctrl-C and ending a stuck call rely on POSIX process groups.
