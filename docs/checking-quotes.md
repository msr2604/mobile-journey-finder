# ✅ Checking quotes

A model sometimes cites a page that does not say what it claims. So every source comes
with the exact words that back the journey, and code, not the model, looks for them.

## 🔍 A real check

```python
from journey_finder.sources import quote_on_page

page = ("Reading lists. Tap the bookmark icon to save an article for later. "
        "Saved articles are available offline, even without a connection.")
for q in ["save an article for later", "Saved articles are available offline",
          "Saved articles are not available offline", "bookmark icon",
          "read anything you like on the moon"]:
    print(quote_on_page(q, page), "|", q)
```

It prints:

```text
True | save an article for later
True | Saved articles are available offline
False | Saved articles are not available offline
False | bookmark icon
False | read anything you like on the moon
```

| Rule | Why |
|---|---|
| fewer than 3 words never counts | two words are on almost any page |
| a loose match must keep the page's "not"s and numbers | so "not available" is not "available" |
| a loose match must come from one place on the page | so two places cannot be stitched together |
| only text a reader sees counts | not scripts, comments or hidden elements |
| a page with almost no text is `unreachable`, not `not_found` | a page built by a script was not really read |

A loose match means most of the quote's runs of four words, in one place. One other
changed word can still pass.

## 🌐 How a page is opened

| Limit | Value |
|---|---|
| addresses | `http(s)` and public hosts only, on every redirect too |
| robots.txt | respected; a site whose robots.txt cannot be read is not read |
| size | 2 MB; a quote past that is `unreachable`, never `not_found` |
| time | 15 s for each wait, 45 s for the whole page |
| redirects | 5 at most |
| blocked hosts | code hosts, translation hosts, app download sites: marked `blocked`, never opened |

## 🩹 One fair chance

After each round, one call (no web) shows the model up to 12 quotes not found. Each comes
with the page's nearest text, 600 characters at most. It may copy the right words or drop the
citation. Code keeps new words only if they are on the page.

"Found" means the words are on the page. Not that the page is right, or that the app still
works that way.
