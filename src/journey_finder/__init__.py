"""journey-finder: a mobile app's user journeys, found in public pages. Journeys come with
their sources; code checks each quote on its page and records the result per quote.

Depends on: the journey list (journey_core.book) and its home (journey_core.workspace),
journey_core.catalog, journey_core.llm and journey_core.stopping. Needs no phone and never
reads the app's source.
"""

__version__ = "0.1.2"

from journey_finder.finder import find_journeys
from journey_finder.researcher import Researcher, ResearchResult

__all__ = ["ResearchResult", "Researcher", "find_journeys"]
