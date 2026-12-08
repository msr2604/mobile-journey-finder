# Contributing

Thanks for helping! 🙌

## Setup

mobile-journey-core (the shared journey list, catalog and model interface) is not on
PyPI yet. With a copy of it beside this folder:

```bash
make setup        # a virtual environment with both packages and the dev tools
make check        # lint (ruff), types (mypy --strict), tests (pytest)
```

Without a local copy, install it from git first:

```bash
python3 -m venv .venv
.venv/bin/pip install "mobile-journey-core @ git+https://github.com/msr2604/mobile-journey-core"
.venv/bin/pip install -e ".[dev]"
```

`make check` is exactly what CI runs, on Python 3.12, 3.13 and 3.14. A change is ready
when it passes. The package uses the standard library and mobile-journey-core only; keep
it that way.

## How the code is organised

Lowest layer first. A part uses only the layers below it:

| Layer | Parts | What |
|---|---|---|
| Base | `estimate`, `lenses`, `prompts` | how many are missing; the angles searched from; what the model is told |
| Checking | `sources` | opening cited pages and looking for the quotes |
| The loop | `researcher` | rounds of searches, the quote repair, the tidy-up, the stop rule |
| Edges | `finder`, `cli`, `__init__`, `__main__` | one call for the whole job; the command; the public API |

These rules are tests, not only words: `tests/test_architecture.py` reads every import
and fails when a part uses something its layer does not allow, when anything touches a
phone or the app's source, starts another program, or needs a package outside the
standard library and mobile-journey-core. If a change trips it, move the code rather than
loosen the rule.

## Changing what the model is told

`prompts.py` holds every instruction, and `prompts.VERSION` names them. Change the
version with the words, so kept replies (`research/round-NN-*.json`) say which prompt
made them.

## Tests

- No test needs the network or a real model: `journey_core.testing.FakeLLM` answers, and
  `SourceChecker(fetch=...)` reads pages from a dict.
- Never run the real `claude` from a test.
- Name a test for the behaviour it protects:
  `test_a_quote_must_be_whole_words_and_at_least_three_of_them`.

## Releasing

PyPI cannot publish a package whose dependency is only on git, so mobile-journey-core
goes to PyPI first.

One-time setup, by a maintainer:

1. On <https://pypi.org>, under *Publishing*, add a pending publisher for GitHub:
   project `mobile-journey-finder`, owner `msr2604`, repository `mobile-journey-finder`,
   workflow `release.yml`, environment `pypi`. No password or token is stored anywhere.
2. In the repository's *Settings → Environments*, create `pypi` with yourself as a
   required reviewer, so nothing is published without your approval.

Each release:

1. Set the version in `src/journey_finder/__init__.py` and `CITATION.cff` (`version`,
   `date-released`), and give `CHANGELOG.md` a section for it. A test fails when they
   disagree.
2. `make check`, commit, push.
3. On GitHub, publish a release with the tag `v` plus the version (`v0.1.0`). The
   `release` workflow checks the tag, tests, builds and, once approved, publishes to PyPI.

## Conduct

Be kind. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
