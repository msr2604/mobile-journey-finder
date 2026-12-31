# mobile-journey-finder

[![ci](https://github.com/msr2604/mobile-journey-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/msr2604/mobile-journey-finder/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/msr2604/mobile-journey-finder/blob/main/LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://github.com/msr2604/mobile-journey-finder/blob/main/CONTRIBUTING.md)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25038397.svg)](https://doi.org/10.5281/zenodo.25038397)

Name a mobile app. Get back a list of what people do with it, read from public pages.
Each journey comes with a quote, and code checks that the quote is really on its page.

![How it works: public pages about the app are read by a model in rounds of searches from different angles; each journey it proposes comes with a quote; code opens each page and checks the quote; the result is a journey list in book.json. Code hosts and translation sites are never read.](https://raw.githubusercontent.com/msr2604/mobile-journey-finder/main/docs/images/how-it-works.svg)

## 🚀 Start

You need Python 3.12+ on macOS or Linux. You also need the `claude` command, signed in to
a Claude plan (`claude auth login`). No phone. The command is `journey-finder`, also installed as
`mobile-journey-finder`.

```bash
pip install mobile-journey-finder

cat > app.toml <<'EOF'
[[app]]
id = "wikipedia"
name = "Wikipedia"
android_package = "org.wikipedia"
EOF
journey-finder app.toml
```

A real run takes minutes and costs plan usage. Below is a real offline run, with a scripted
model and one scripted page, as in the tests:

```text
journey-finder: research round 1: 2 new journeys (2 in the list)
journey-finder: quote repair after round 1: 1 shown, 0 fixed, 0 dropped
2 journeys found, saved in journeys/wikipedia/android/book.json
quotes checked on their page: 1 found on the page, 1 NOT found on the page
backed by a quote found on its page: 1 of 2
stopped after 1 round: round limit reached (1)
still missing, roughly: 0 (an estimate of about 2 in all, from how often each was found; a rough guide, not a count)
read it: journey-finder show journeys/wikipedia/android
```

## 📥 Input → 📤 Output

| Item | What |
|---|---|
| **Takes in** | an `app.toml` with one or more `[[app]]` tables: `id`, `name`, and `android_package` or `ios_bundle` |
| **Gives back** | `book.json` (the journeys, each quote marked `found`, `not_found`, `unreachable` or `blocked`), `events.jsonl`, `research/` |
| **Exit codes** | 0 done · 2 bad input · 3 no model answer or plan limit · 130 Ctrl-C · 143/129 killed |
| **Depends on** | [mobile-journey-core](https://github.com/msr2604/mobile-journey-core), the `claude` command (or an API key with `--backend api`), the public web |

## 🧩 Use it in code

```python
from pathlib import Path
from journey_core.catalog import Platform, read_catalog
from journey_finder import find_journeys

app = read_catalog(Path("app.toml"))[0]
result = find_journeys(app, Platform.ANDROID, Path("found/wikipedia"), rounds=4)
print(result.journeys, "journeys;", result.stopped)
```

## 📚 More

- [usage](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/usage.md): flags, `show`, Ctrl-C, the api backend
- [output](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/output.md): every file and field
- [how it works](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/how-it-works.md) and [checking quotes](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/checking-quotes.md)
- [safety](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/safety.md), [what leaves your machine](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/what-leaves-your-machine.md), [responsible use](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/responsible-use.md)
- [the family map](https://github.com/msr2604/mobile-journeys/blob/main/docs/ARCHITECTURE.md#-the-packages): the sister packages, and when to use which
- [similar tools](https://github.com/msr2604/mobile-journey-finder/blob/main/docs/SIMILAR.md) · [inside the package](https://github.com/msr2604/mobile-journey-finder/blob/main/src/journey_finder/README.md)

## 🤝 Help

Questions and bugs: [open an issue](https://github.com/msr2604/mobile-journey-finder/issues). Security: [SECURITY.md](https://github.com/msr2604/mobile-journey-finder/blob/main/SECURITY.md). Changing the code: [CONTRIBUTING.md](https://github.com/msr2604/mobile-journey-finder/blob/main/CONTRIBUTING.md).
Using it? [Tell us with this short form](https://github.com/msr2604/mobile-journey-finder/issues/new?template=using-this.yml); tick the box to be added to [ADOPTERS.md](https://github.com/msr2604/mobile-journey-finder/blob/main/ADOPTERS.md).

## 📜 Licence

Apache-2.0 ([LICENSE](https://github.com/msr2604/mobile-journey-finder/blob/main/LICENSE), [NOTICE](https://github.com/msr2604/mobile-journey-finder/blob/main/NOTICE)). To cite it, use GitHub's **Cite this repository** button ([CITATION.cff](https://github.com/msr2604/mobile-journey-finder/blob/main/CITATION.cff)) or the DOI [10.5281/zenodo.25038397](https://doi.org/10.5281/zenodo.25038397).
Author: Mayuresh Raut ([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)).
App names are the trademarks of their owners; this project is not affiliated with them.
