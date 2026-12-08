"""How many journeys are there to find? An estimate from how often each one was found.

Research runs many independent searches. A journey found by several of them is easy to
find; one found by a single search was nearly missed, which suggests others *were* missed.
The Chao1 estimator turns that into a number:

    estimated total = found + f1² / (2 · f2)

where f1 is the number of journeys found by exactly one search and f2 by exactly two.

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
    estimated: float       # Chao1 estimate of how many there are
    once: int              # found by exactly one search (f1)
    twice: int             # found by exactly two (f2)

    @property
    def share(self) -> float:
        return self.found / self.estimated if self.estimated else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "estimated": round(self.estimated, 1),
                "share": round(self.share, 3)}


def chao1(times_found: Iterable[int]) -> Estimate | None:
    """`times_found`: for each journey, how many searches found it. None when no journey
    has a recorded search (older research did not record them)."""
    counts = [n for n in times_found if n > 0]
    if not counts:
        return None
    found, once, twice = len(counts), counts.count(1), counts.count(2)
    # the bias-corrected form when nothing was found exactly twice
    unseen = once * once / (2 * twice) if twice else once * (once - 1) / 2
    return Estimate(found=found, estimated=found + unseen, once=once, twice=twice)
