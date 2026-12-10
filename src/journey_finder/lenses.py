"""The angles research looks from. Each probe takes one lens, so probes do not all read the
same pages; later lenses exist to find what the first ones missed."""

from collections.abc import Collection
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Lens:
    key: str
    brief: str


FIRST_ROUND: tuple[Lens, ...] = (
    Lens("purpose",
         "What problem does this product solve, and for whom? Read how the maker describes it "
         "(official site, store listings, press) and name the journeys at the heart of it."),
    Lens("everyday",
         "What do people do with it day to day, step by step? Read the help centre, FAQ, user "
         "guides, tutorials and how-to articles."),
    Lens("first-party",
         "The maker's own lists of what the app does: its store listing and the 'what's new' "
         "notes of recent versions, its help centre, FAQ and support pages. These name "
         "features, settings and where they sit more completely than anyone else. Note when "
         "they say a feature is only for some regions, accounts, devices or plans. Never "
         "the app's code repository or its translation files."),
    Lens("setup-and-settings",
         "First launch, onboarding, settings, personalisation, offline use, data and less "
         "common tasks. Read help pages, release notes and the product blog."),
    Lens("user-voice",
         "What do users praise, ask about and complain about? Which tasks do they mention "
         "most? Read store reviews, Reddit, forums, community Q&A and press reviews."),
)

LATER_ROUNDS: tuple[Lens, ...] = (
    Lens("newcomer",
         "A first-time user: what do they try in their first five minutes, and what do "
         "guides for beginners tell them to do?"),
    Lens("power-user",
         "A long-time, heavy user: shortcuts, advanced features, customisation, widgets, "
         "gestures, tips-and-tricks articles."),
    Lens("recent-features",
         "Features added in the last two years: release notes, changelogs, announcement "
         "posts, 'what's new' articles."),
    Lens("similar-apps",
         "Comparisons with similar apps and alternatives: what do reviewers expect such an "
         "app to do, and which of those does this one offer?"),
    Lens("situations",
         "Situations rather than features: travelling or offline, one-handed, in a hurry, "
         "low vision or other accessibility needs, sharing with someone else."),
    Lens("content-and-discovery",
         "How people find things to look at when they have nothing specific in mind: feeds, "
         "recommendations, browsing, random, nearby, trending, history."),
)

GAP = Lens(
    "gaps",
    "Look for what is still missing. Compare the list with everything public about the app "
    "and search for features, screens or uses the list does not cover yet.")


def rounds(parallel: int, skip: Collection[str] = ()) -> list[tuple[Lens, ...]]:
    """The fixed lenses in batches of `parallel`, leaving out those in `skip` (answered in
    an earlier run); after them every round is one gap probe."""
    ordered = tuple(lens for lens in FIRST_ROUND + LATER_ROUNDS if lens.key not in skip)
    return [ordered[i:i + parallel] for i in range(0, len(ordered), parallel)]
