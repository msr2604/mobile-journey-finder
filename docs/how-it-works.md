# 🧭 How it works

Research runs in rounds of a few searches at once. Each search has its own angle and sees
the list so far.

## 🔁 One round

```mermaid
sequenceDiagram
    autonumber
    participant F as journey-finder
    participant M as Model
    participant W as Public web
    participant B as book.json
    F->>M: searches at once, each from its own angle, with the list so far
    M->>W: web search and page reads (code hosts blocked)
    M-->>F: changes: add / update / remove, each with page + quote
    F->>B: apply them, within limits
    F->>W: code opens each cited page
    F->>B: mark each quote found / not found / unreachable / blocked
    F->>M: quotes not found, with the page's nearest text (no web)
    M-->>F: the right words, or drop the citation
    F->>B: keep only words that are really on the page
    F->>M: tidy up: name duplicates (no web)
    F->>B: merge them
```

## 🔭 The angles

With the default 4 searches at once:

| Round | Angles |
|---|---|
| 1 | `purpose`, `everyday`, `first-party` (the maker's own pages), `setup-and-settings` |
| 2 | `user-voice` (reviews, forums), `newcomer`, `power-user`, `recent-features` |
| 3 | `similar-apps`, `situations`, `content-and-discovery` |
| 4 and on | one `gaps` search: what is still missing |

A second run on the same folder skips angles that were already answered.

## ⏹️ When it stops

It stops when all of these hold:

- every angle was asked once,
- two answered rounds in a row added nothing new,
- two minutes passed with no new journey (`--quiet-seconds`).

Or after 12 answered rounds (`--rounds`), or when the model fails two rounds in a row.

## 📊 How many it may have missed

From `seen_by` it estimates how many journeys there are in all (Chao2). q1 counts journeys
found by one search, q2 by two; m is the number of searches:

```text
estimated total = found + (m - 1) / m · q1² / (2 · q2)
```

When no journey was found more than once, it gives no estimate. Read it as a rough guide. The
searches share a model and often the same pages, so they are not truly independent.
