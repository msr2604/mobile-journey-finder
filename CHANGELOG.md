# Changelog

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
