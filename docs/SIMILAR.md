# Similar tools

Other work turns public text about an app into features, user stories or test scenarios,
or checks that a model's citations are real. Here is how `journey-finder` relates to the
ones we looked at (December 2026, a short search, not a survey).

| Tool | What it does | What we learned / how we differ |
|---|---|---|
| [LLM-Cure](https://arxiv.org/abs/2409.15724) | Tags the features users mention in reviews, compares them with competitors' reviews and suggests improvements. | Reviews are a rich but noisy source. We read them as one angle of five (`user-voice`), and read the maker's own pages first, since they name features most completely. |
| [Feature-sentiment extraction with LLMs](https://arxiv.org/abs/2409.07162) | Measures how well models pull app features (and how users feel about them) out of reviews. | Models do well on store descriptions and worse on informal reviews. Same conclusion: first-party pages first, and every claim tied to a quote we can check. |
| [ScenGen](https://arxiv.org/abs/2506.05079) | Several model agents walk an app's screens to carry out a given test scenario. | It starts from scenarios someone wrote. We produce that input: the scenarios (journeys), each with a goal, steps and where it probably starts. |
| [LELANTE](https://arxiv.org/abs/2504.20896), [GPTDroid](https://arxiv.org/abs/2305.09434) | Run plain-language test cases on Android, or explore an app's screens with a model. | They need tasks, or find them only by wandering the app. Our list gives them the tasks and a yardstick for coverage, found without a phone. |
| [citefact](https://pypi.org/project/citefact/), [urlhealth](https://arxiv.org/abs/2604.03173) | Check that a quoted passage is really in its cited source; check that cited URLs are alive. | A live page is not a supporting page: we check the words, not just the address, and report "found", "not found", "unreachable" and "blocked" apart. |

## A lesson we applied

Citation checkers report, per claim, whether it is backed at all, not only per quote. So
`journey-finder` now says how many journeys have at least one quote found on its page
("backed by a quote found on its page: 22 of 23"), and `journey-finder show` marks each
journey that has none yet. That makes the weak ones easy to spot and re-check.

## Ideas for later

- **Altered quotes.** Quotes are matched loosely so that a page's reflowed text still
  counts. A loose match now keeps the page's negations and numbers and must come from
  one place on the page, but one other changed word can still pass. Comparing the
  changed words' meaning would catch more.
- **Review mining as its own step.** Many reviews name tasks the help pages do not. A
  separate pass over store reviews, kept apart in `seen_by`, would show which journeys
  come only from users.
- **Platform-specific pages.** Evidence already has a `platform` field; preferring pages
  about the chosen platform (Android or iOS) would cut cross-platform mix-ups.
