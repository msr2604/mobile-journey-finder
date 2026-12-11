# Contributing

Thanks for helping!

## 🚀 Set up and check

```bash
make setup        # a virtual environment with the package and the dev tools
make check        # ruff, mypy --strict, pytest: what CI runs
```

To work on mobile-journey-core at the same time, keep it beside this folder and run
`make setup CORE="-e ../mobile-journey-core"`. CI runs Python 3.12 to 3.15.

## 🧩 How the code is organised

Lowest layer first. A part uses only the layers below it.

| Layer | Parts | What |
|---|---|---|
| Base | `estimate`, `lenses`, `prompts` | how many are missing; the angles; what the model is told |
| Checking | `sources` | opening cited pages and looking for the quotes |
| The loop | `researcher` | rounds, quote repair, tidy-up, the stop rule |
| Edges | `finder`, `cli`, `__init__`, `__main__` | one call for the job; the command; the public API |

`tests/test_architecture.py` checks every import. It wants layers kept, no phone, no app
source, and only the standard library and mobile-journey-core. Only `finder.py` starts
programs: the `claude` calls core asks for. If it trips, move the code.

## 🗣️ Changing what the model is told

`prompts.py` holds every instruction. Change `prompts.VERSION` with the words, so kept
replies say which prompt made them.

## 🧪 Tests

- No test uses the network or a real model. `journey_core.testing.FakeLLM` answers, and
  `SourceChecker(fetch=...)` reads pages from a dict.

## 🏷️ Releasing

mobile-journey-core goes to PyPI first.

1. Set the version in `src/journey_finder/__init__.py` and `CITATION.cff` (`version`,
   `date-released`). Give `CHANGELOG.md` a section. A test fails when they disagree.
2. `make check`, commit, push.
3. Publish a GitHub release tagged `v0.1.0` (the version). The `release` workflow tests,
   builds and publishes to PyPI by trusted publishing: no token is stored.

## 🤝 Conduct

Be kind. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
