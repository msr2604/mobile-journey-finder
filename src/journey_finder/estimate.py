"""How many journeys are there to find? An estimate from how often each one was found.

Research runs many independent searches. A journey found by several of them is easy to
find; one found by a single search was nearly missed, which suggests others *were* missed.
Each search either finds a journey or not (incidence, not abundance), so this is the Chao2
estimator, with its correction for the number of searches m:

    estimated total = found + (m - 1) / m · q1² / (2 · q2)

where q1 is the number of journeys found by exactly one search and q2 by exactly two. When
no journey was found twice there is nothing to go on (every journey nearly missed), so no
estimate is given rather than a very large one.

Read it as a floor, not a promise. It is a lower bound; it assumes the searches are
independent (ours share a model and often the same pages, so they are not, quite); and
with few searches it can say "complete" too early. It is shown beside the stop rule, not
used in place of it.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Estimate:
    found: int             # journeys found, with at least one recorded search
    estimated: float       # Chao2 estimate of how many there are
    once: int              # found by exactly one search (q1)
    twice: int             # found by exactly two (q2)
    searches: int = 0      # searches answered (m)

    @property
    def share(self) -> float:
        return self.found / self.estimated if self.estimated else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "estimated": round(self.estimated, 1),
                "share": round(self.share, 3)}


def chao2(times_found: Iterable[int], searches: int) -> Estimate | None:
    """`times_found`: for each journey, how many searches found it; `searches`: how many
    searches answered (m). None when no journey has a recorded search (older research did
    not record them), or none was found more than once (nothing to estimate from)."""
    counts = [n for n in times_found if n > 0]
    if not counts or all(n == 1 for n in counts):
        return None
    m = max(searches, *counts)
    found, once, twice = len(counts), counts.count(1), counts.count(2)
    # the bias-corrected form when nothing was found exactly twice
    unseen = once * once / (2 * twice) if twice else once * (once - 1) / 2
    return Estimate(found=found, estimated=found + (m - 1) / m * unseen, once=once,
                    twice=twice, searches=m)


def chao1(times_found: Iterable[int]) -> Estimate | None:
    """The old name, kept for callers that do not know how many searches ran: `chao2`, with
    the number of searches taken as the most times any journey was found."""
    return chao2(times_found, searches=0)
