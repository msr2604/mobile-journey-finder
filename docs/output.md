# 📤 What it writes

All in one folder: `--out`, by default `journeys/APP-ID/PLATFORM/`.

| File | What |
|---|---|
| `book.json` | the journey list, saved after every change |
| `events.jsonl` | every change, in order: who did what |
| `research/round-NN-<angle>.json` | each search's raw reply, with model, tokens, cost and prompt version |
| `research/round-NN-repair.json`, `-tidy.json` | the quote repair and the tidy-up replies |
| `research/untidied.json` | journeys no tidy-up has looked at yet |
| `research/pages/` | the text of each cited page, reused for 7 days |

## 📘 One journey in book.json

From the same run, trimmed:

```json
{
 "id": "save-an-article-for-later",
 "name": "Save an article for later",
 "goal": "wants to save an article for later",
 "steps": ["open an article", "tap the bookmark icon"],
 "importance": 0.9,
 "origin": "research",
 "status": "proposed",
 "needs_account": false,
 "evidence": [
  {"note": "help page", "source": "https://example.org/help/reading-lists",
   "quote": "save an article for later", "page_date": "", "platform": "",
   "checked": "found"}
 ],
 "seen_by": ["r1:purpose", "r1:everyday", "r1:first-party", "r1:setup-and-settings"],
 "conditions": [],
 "entry_point": ""
}
```

| Field | Meaning |
|---|---|
| `evidence[].checked` | `found`, `not_found`, `unreachable` (could not be read) or `blocked` (a code host: not opened) |
| `seen_by` | the searches that found it. Found by many: easy to find. Found by one: nearly missed |
| `conditions` | what it is only available under, when a source says so (region, account type, flag, hardware, paid tier, platform) |
| `entry_point`, button and screen names | guesses until someone walks the journey in the app |

Empty fields are for tools that walk the journey later. All fields:
[core's contract.md](https://github.com/msr2604/mobile-journey-core/blob/main/docs/contract.md).
With `--json`, the list also has `cost_usd`: the calls at API list prices. On a plan you
pay the plan. It is `null` for a run stopped at once.
