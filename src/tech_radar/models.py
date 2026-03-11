from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .utils import canonicalize_url, event_key_from_title, stable_hash


@dataclass(slots=True)
class SourceConfig:
    id: str
    name: str
    kind: str
    url: str
    tier: str
    category: str
    weight: float = 1.0
    tags: list[str] = field(default_factory=list)
    max_items: int = 25


@dataclass(slots=True)
class Article:
    source_id: str
    source_name: str
    source_tier: str
    source_weight: float
    category: str
    title: str
    summary: str
    url: str
    published_at: datetime
    discovered_at: datetime
    author: str = ""
    tags: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    related_urls: list[str] = field(default_factory=list)
    score: int = 0
    component_scores: dict[str, int] = field(default_factory=dict)
    why_important: str = ""
    llm_score: int | None = None
    llm_confidence: float = 0.0
    llm_reason: str = ""
    recommended_action: str = ""
    llm_model: str = ""
    llm_scored_at: datetime | None = None
    final_score: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    canonical_url: str = ""
    fingerprint: str = ""
    event_key: str = ""
    id: str = ""

    def finalize_identity(self) -> None:
        self.canonical_url = canonicalize_url(self.url)
        self.fingerprint = stable_hash([self.canonical_url, self.title])
        self.event_key = event_key_from_title(self.title)
        self.id = stable_hash([self.source_id, self.fingerprint])
        if not self.final_score:
            self.final_score = self.score
