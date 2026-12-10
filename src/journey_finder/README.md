# journey_finder

What do people use this app for? Journeys are found from public information only, never
from the app's source and never from the app itself.

| Item | What |
|---|---|
| **Takes in** | an app (an `[[app]]` table: its name, package and sites) and its public pages: store listing, help pages, release notes, reviews |
| **Gives back** | a journey list (`book.json`): each journey with a goal, a guessed entry point, steps, the conditions it depends on and the quotes that back it, each quote checked on its page |
| **Uses a model** | yes, with web search and fetch and nothing else |
| **Depends on** | `journey_core`: the journey list (`book`), its folder (`workspace`), the app catalog (`catalog`), the model interface (`llm`) and the stop rule (`stopping`) |

## Use it alone

```bash
journey-finder examples/app.toml        # needs no phone
journey-finder show journeys/wikipedia/android
```

Or from Python: `journey_finder.find_journeys(app, platform, folder)`.

## How it works

```mermaid
flowchart LR
    L["Lenses<br/>(new user, daily use,<br/>settings, edge cases...)"] --> S["Searches,<br/>several at once"]
    S --> J["Journeys with<br/>quoted sources"]
    J --> C["Code opens each page<br/>and looks for the quote"]
    C --> B[("The journey list")]
    B -- "nothing new in 2 rounds" --> Stop["stop"]
```

- **Quotes are checked.** A journey cites pages with the exact words that support it; code
  fetches each page and looks for those words.
- **A quote not found is put right while research runs.** After each round, one extra
  call (no web) shows the model up to 12 such quotes, each once, with the page's own text
  closest to it (at most 600 characters). The model copies the right words or drops the
  citation. Code looks the new words up on the page again and keeps them only if they are
  there; a quote the model leaves or cannot fix stays marked "not found". The reply is
  kept as `round-NN-repair.json`.
- **Duplicates are merged after each round.** Searches that run at once find the same
  task several times. One extra call (no web) names the duplicates; each is removed only
  as the duplicate of a journey that stays, which takes over its sources. One journey
  takes in at most six others, and a share of the round's journeys always stays. The
  reply is kept as `round-NN-tidy.json`. If the call fails, `untidied.json` remembers
  which journeys still wait, and the next round or the next run tidies them.
- **The maker's own pages come first.** One first-round lens reads the app's store listing
  and its "what's new" notes, its help centre, FAQ and support pages: they list features
  most completely. Never its code repository or its translation files.
- **Names are hints.** The buttons and screens a journey names are guesses until someone
  walks the journey in the app; a tool that walks it should match them by meaning, not
  exact text.
- **Conditions are written down.** When a source says a journey is only available under
  something (a region or language, a kind of account, a feature flag or experimental
  setting, hardware, a paid tier, a platform), it is kept on the journey as a condition,
  so a walk can tell "not in this setup" from "not in the app". None is guessed.
- **Completeness is estimated.** Every search that finds a journey is recorded, which
  gives "found N of about M" and not only "we stopped finding more".
- **Research stays off the app's source**, so it stays independent of the code: pages on
  source-code hosts and their copies, translation hosts (the app's strings), app-binary
  sites and the app's own repository hosts are refused to the model's page fetches and
  left out of its web search results, and the quote check never opens one (it is marked
  "blocked"). With Claude Code, a hook in `journey_core.llm` adds them to every search's
  blocked sites, and a search whose hook cannot run is refused.

## Inside

`finder.py` one call for the whole job · `researcher.py` the loop · `lenses.py` the angles
it searches from · `prompts.py` what the model is told · `sources.py` checking quotes ·
`estimate.py` how many there are in all · `cli.py` the `journey-finder` command
