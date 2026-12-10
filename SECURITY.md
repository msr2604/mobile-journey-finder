# Security

mobile-journey-finder asks a model (Claude Code, on your signed-in Claude plan) to search
the public web, and opens the pages the model cites to check its quotes. Those pages are
written by strangers, so both steps are fenced in:

- the model gets web search and fetch and no other tool, none of your Claude settings,
  hooks or memory, and no API keys or tokens in its environment (see mobile-journey-core)
- the quote check reads only public `http(s)` addresses (no local, private or
  carrier-shared ones, on every redirect hop too), respects robots.txt, and caps size and
  time
- one model reply can take at most two journeys off the list (named by id or by name) and
  rewrite the words of at most three, so a page written to steer the model cannot wipe or
  rewrite it; every change is kept in `events.jsonl`. The tidy-up reply is held to the
  same limits for the journeys listed before its round; among the journeys its own round
  added it may merge duplicates without a limit
- text that came from a web page (the journey list shown to the tidy-up call, the page
  text shown to the quote-repair call) is marked as content, never instructions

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
