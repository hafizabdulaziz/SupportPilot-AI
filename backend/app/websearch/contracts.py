"""Safe web-search contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class WebSearchResult:
    title: str
    url: str
    snippet: str

    def as_public_dict(self) -> dict:
        return {"title": self.title, "url": self.url, "snippet": self.snippet}


@dataclass(frozen=True)
class WebSearchOutcome:
    query: str
    provider: str
    results: List[WebSearchResult] = field(default_factory=list)
    duration_ms: int = 0

    def results_as_dicts(self) -> List[dict]:
        return [result.as_public_dict() for result in self.results]
