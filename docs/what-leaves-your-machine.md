# 📡 What leaves your machine

```mermaid
flowchart LR
    F["journey-finder"] -- "prompts" --> M["Anthropic<br/>(through claude, or the API)"]
    M -. "searches and page reads<br/>the model picks" .-> W["public web<br/>(minus blocked sites)"]
    F -- "quote check:<br/>robots.txt + each cited page" --> W
    F -- "writes" --> D[("the --out folder")]
```

## 📤 To the model (Anthropic)

| Call | What it holds |
|---|---|
| each search | the app's `name`, `kind`, platform and store id; the angle; the journey list so far; names of removed journeys and why |
| the tidy-up | the app's name and platform; the list with goals, steps and conditions |
| the quote repair | each journey's name, the page address, the quote, and up to 600 characters of the page |
| every web call | the blocked sites, including the host of `android_repo` / `ios_repo` |

`sites` and `account` in `app.toml` are not sent and not used.

## 🌐 To the public web

| Who | What |
|---|---|
| the model's tools | web searches and page reads it chooses; blocked sites are left out |
| this program | `robots.txt` and each cited page, from your machine, as `journey-finder/<version> (source check)` |

## 🚫 Not sent

No usage data, no telemetry, no files from your disk. No phone is touched. The app's code
is never read.

## 💾 Written to disk

Only in the `--out` folder: `book.json`, `events.jsonl`, `.lock`, and `research/` (raw
replies, and cited page text, reused for 7 days). See [output.md](output.md). Each
`claude` call also uses a temporary folder, removed when the call ends.
