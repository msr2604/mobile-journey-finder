# journey_finder

What do people use this app for? Journeys come from public pages only: never the app's
source, never the app itself.

| Item | What |
|---|---|
| **Takes in** | an `[[app]]` table: `id`, `name`, `kind`, store id; repo fields only to block their hosts |
| **Gives back** | a journey list (`book.json`): goal, guessed start, steps, conditions, and quotes, each checked on its page |
| **Uses a model** | yes, with web search and fetch and nothing else |
| **Depends on** | `journey_core`: `book`, `workspace`, `catalog`, `llm`, `stopping` |

## Use it alone

```bash
journey-finder app.toml                       # needs no phone
journey-finder show journeys/wikipedia/android
```

From Python: `journey_finder.find_journeys(app, platform, folder)`. Pass `llm=` for your
own model and `checker=` for your own page reader.

## How it works

```mermaid
flowchart LR
    L["Angles<br/>(purpose, everyday,<br/>first-party...)"] --> S["Searches,<br/>several at once"]
    S --> J["Journeys with<br/>quoted sources"]
    J --> C["Code opens each page<br/>and looks for the quote"]
    C --> R["Repair: one more try<br/>for quotes not found"]
    R --> T["Tidy-up:<br/>merge duplicates"]
    T --> B[("book.json")]
    B -- "nothing new in 2 rounds" --> Stop["stop"]
```

More: [how-it-works.md](../../docs/how-it-works.md),
[checking-quotes.md](../../docs/checking-quotes.md), [safety.md](../../docs/safety.md).

## Inside

`finder.py` one call for the whole job · `researcher.py` the rounds, repair and tidy-up ·
`lenses.py` the angles · `prompts.py` what the model is told · `sources.py` checking
quotes · `estimate.py` how many there are in all · `cli.py` the command
