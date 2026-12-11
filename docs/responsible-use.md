# 🤝 Responsible use

The finder reads public pages about an app. It needs no phone and never signs in.

| Do | Don't |
|---|---|
| look up apps you have a reason to test | use it to copy another maker's product |
| keep the blocked-site list as it is | point it at an app's source code or app files |
| respect site terms; it obeys robots.txt | remove the robots.txt check |
| check a journey in the app before you trust it | read "found on the page" as "true" |
| keep personal data out of `app.toml` | put people's names, emails or logins in it |
| watch the cost on `--backend api` | leave a billed run unwatched |

## 🛡️ What it does for you

| Help | Where |
|---|---|
| journeys that need an account are marked `out_of_scope`, never walked | mobile-journey-core's `book` |
| code hosts, translation hosts and app download sites are never read | `prompts.BLOCKED_DOMAINS` |
| only public addresses; robots.txt respected | `sources.py` |
| one web page cannot wipe or flood the list | [safety.md](safety.md) |

## ⚠️ What it does not do

- It does not check that a page is true, or that the app still works that way.
- It does not check that you may test an app.
- On `--backend api`, it sets no spending limit.

The walk that follows (another tool) should stay signed out, on an emulator or test phone.
