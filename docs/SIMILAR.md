# 🔎 Similar tools

Other work turns public text about an app into features or test scenarios, or checks that
citations are real. This is how `journey-finder` relates to the ones we looked at. It was
a short search in December 2026, not a survey.

| Tool | What it does | How the finder differs |
|---|---|---|
| [LLM-Cure](https://arxiv.org/abs/2409.15724) | finds the features users mention in reviews | reviews are one angle of many (`user-voice`); the maker's own pages come first |
| [Feature-sentiment extraction with LLMs](https://arxiv.org/abs/2409.07162) | pulls app features out of reviews | every journey is tied to a quote that code checks |
| [ScenGen](https://arxiv.org/abs/2506.05079) | model agents carry out a given test scenario | the finder writes that input: the journeys |
| [LELANTE](https://arxiv.org/abs/2504.20896), [GPTDroid](https://arxiv.org/abs/2305.09434) | run test cases, or explore screens, with a model | the finder gives them tasks and a yardstick, with no phone |
| [citefact](https://pypi.org/project/citefact/), [urlhealth](https://arxiv.org/abs/2604.03173) | check a quote is in its source; check a link is alive | a live page is not a supporting page: the finder checks the words |

Not built yet: comparing the meaning of changed words in a loose match; reviews as a step
of their own; preferring pages about the chosen platform.
