# Security

mobile-journey-finder asks a model to search the public web, and opens the pages the
model cites to check its quotes. Those pages are written by strangers, so both steps are
fenced in:

- the model gets web search and fetch and no other tool
- on the default backend (Claude Code, on your signed-in Claude plan) it also gets none of
  your Claude settings, hooks or memory, and no API keys or tokens in its environment (see
  mobile-journey-core)
- the quote check reads only public `http(s)` addresses (no local, private or
  carrier-shared ones, on every redirect hop too), respects robots.txt, and caps size and
  time
- one model reply can take at most two journeys off the list (named by id or by name),
  bring at most two account-only ones back, rewrite at most three (name, goal, steps,
  end, where it starts, what it needs first, conditions), add at most 40, and cite at
  most 60 pages (four for one journey). So a page written to steer the model cannot wipe,
  rewrite or flood the list in one reply. A reply can still change how important it says
  each journey is, which orders the list. Every change is kept in `events.jsonl`
- the tidy-up reply only merges duplicates: a journey leaves the list only as the
  duplicate of another that stays. For journeys an earlier tidy-up went over, it is held
  to the limits above. Among the others (its round's new ones) one journey takes in at
  most six, and at least one in five stays (with four searches at once). In a first
  round those are the whole list: a steered tidy-up could remove up to four fifths of
  it, and a removed name is not added again. Its reply is kept in `research/`
- text that came from a web page (the journey list shown to the tidy-up call; the page
  text, quote, journey name and address shown to the quote-repair call) is marked as
  content, never instructions. In the quote-repair call the page text sits in a tag whose
  name is random for each call, and none of the four keeps a `<` or `>`

## The api backend

With `--backend api` the model is called through the Anthropic API with your key. What
differs:

- every call is billed to the key's account, and this tool sets no spending limit
- none of the Claude Code isolation applies (Claude Code is not used): the key is in this
  program's environment for the whole run
- a call in flight cannot be ended: stopping at once leaves it running, and billed
- copies of blocked sites (archives, translators, readers) are blocked by a fixed list of
  such services, not by reading each address as the default backend does; a copy service
  not on the list gets through. The quote check still refuses such a page on both backends

The api backend is new: it is tested against a stand-in for the API and is not yet in
daily use.

## Reporting a problem

Please report a vulnerability privately through GitHub: the repository's **Security** tab,
then **Report a vulnerability**. Do not open a public issue for it.

Useful to include: what you ran, what happened, and what should have happened. Examples of
what counts:

- the quote check reaching a private or local address
- a web page making the model or the tool do something beyond the research
- a password, token or key ending up in a message, a log or the output folder
- writing files outside the folder it was given

You will get an answer within a week. Fixes are released as soon as they are ready, and
the reporter is credited unless they prefer not to be.

## Supported versions

Only the latest release is supported.
