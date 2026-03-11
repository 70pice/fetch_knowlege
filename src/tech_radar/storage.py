from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .models import Article
from .utils import parse_datetime, to_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    event_key TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_tier TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    author TEXT NOT NULL,
    published_at TEXT NOT NULL,
    discovered_at TEXT NOT NULL,
    score INTEGER NOT NULL,
    source_score INTEGER NOT NULL,
    novelty_score INTEGER NOT NULL,
    depth_score INTEGER NOT NULL,
    landing_score INTEGER NOT NULL,
    impact_score INTEGER NOT NULL,
    why_important TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    signals_json TEXT NOT NULL,
    related_urls_json TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    llm_score INTEGER,
    llm_confidence REAL NOT NULL DEFAULT 0,
    llm_reason TEXT NOT NULL DEFAULT '',
    recommended_action TEXT NOT NULL DEFAULT '',
    final_score INTEGER NOT NULL DEFAULT 0,
    llm_model TEXT NOT NULL DEFAULT '',
    llm_scored_at TEXT NOT NULL DEFAULT '',
    UNIQUE(source_id, fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_articles_published_at ON articles (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_event_key ON articles (event_key);
CREATE INDEX IF NOT EXISTS idx_articles_score ON articles (score DESC);
"""

EXPECTED_COLUMNS = {
    "llm_score": "ALTER TABLE articles ADD COLUMN llm_score INTEGER",
    "llm_confidence": "ALTER TABLE articles ADD COLUMN llm_confidence REAL NOT NULL DEFAULT 0",
    "llm_reason": "ALTER TABLE articles ADD COLUMN llm_reason TEXT NOT NULL DEFAULT ''",
    "recommended_action": "ALTER TABLE articles ADD COLUMN recommended_action TEXT NOT NULL DEFAULT ''",
    "final_score": "ALTER TABLE articles ADD COLUMN final_score INTEGER NOT NULL DEFAULT 0",
    "llm_model": "ALTER TABLE articles ADD COLUMN llm_model TEXT NOT NULL DEFAULT ''",
    "llm_scored_at": "ALTER TABLE articles ADD COLUMN llm_scored_at TEXT NOT NULL DEFAULT ''",
}


class Storage:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            self._ensure_columns(connection)
            connection.execute("CREATE INDEX IF NOT EXISTS idx_articles_final_score ON articles (final_score DESC)")
            connection.execute("UPDATE articles SET final_score = score WHERE final_score = 0")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def upsert_articles(self, articles: list[Article]) -> int:
        if not articles:
            return 0

        with self.connect() as connection:
            connection.executemany(
                """
                INSERT INTO articles (
                    id, fingerprint, event_key, source_id, source_name, source_tier, category,
                    title, summary, url, canonical_url, author, published_at, discovered_at, score,
                    source_score, novelty_score, depth_score, landing_score, impact_score,
                    why_important, tags_json, signals_json, related_urls_json, raw_json,
                    llm_score, llm_confidence, llm_reason, recommended_action, final_score,
                    llm_model, llm_scored_at
                ) VALUES (
                    :id, :fingerprint, :event_key, :source_id, :source_name, :source_tier, :category,
                    :title, :summary, :url, :canonical_url, :author, :published_at, :discovered_at, :score,
                    :source_score, :novelty_score, :depth_score, :landing_score, :impact_score,
                    :why_important, :tags_json, :signals_json, :related_urls_json, :raw_json,
                    :llm_score, :llm_confidence, :llm_reason, :recommended_action, :final_score,
                    :llm_model, :llm_scored_at
                )
                ON CONFLICT(source_id, fingerprint) DO UPDATE SET
                    event_key = excluded.event_key,
                    title = excluded.title,
                    summary = excluded.summary,
                    url = excluded.url,
                    canonical_url = excluded.canonical_url,
                    author = excluded.author,
                    published_at = excluded.published_at,
                    discovered_at = excluded.discovered_at,
                    score = excluded.score,
                    source_score = excluded.source_score,
                    novelty_score = excluded.novelty_score,
                    depth_score = excluded.depth_score,
                    landing_score = excluded.landing_score,
                    impact_score = excluded.impact_score,
                    why_important = excluded.why_important,
                    tags_json = excluded.tags_json,
                    signals_json = excluded.signals_json,
                    related_urls_json = excluded.related_urls_json,
                    raw_json = excluded.raw_json,
                    llm_score = excluded.llm_score,
                    llm_confidence = excluded.llm_confidence,
                    llm_reason = excluded.llm_reason,
                    recommended_action = excluded.recommended_action,
                    final_score = excluded.final_score,
                    llm_model = excluded.llm_model,
                    llm_scored_at = excluded.llm_scored_at
                """,
                [self._serialize_article(article) for article in articles],
            )
            return len(articles)

    def get_articles(self, start: datetime, end: datetime) -> list[Article]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM articles
                WHERE published_at >= ? AND published_at <= ?
                ORDER BY final_score DESC, published_at DESC
                """,
                (to_iso(start), to_iso(end)),
            ).fetchall()
        return [self._deserialize_article(row) for row in rows]

    def _ensure_columns(self, connection: sqlite3.Connection) -> None:
        rows = connection.execute("PRAGMA table_info(articles)").fetchall()
        existing = {row["name"] for row in rows}
        for column, ddl in EXPECTED_COLUMNS.items():
            if column in existing:
                continue
            connection.execute(ddl)

    def _serialize_article(self, article: Article) -> dict[str, object]:
        component_scores = article.component_scores
        return {
            "id": article.id,
            "fingerprint": article.fingerprint,
            "event_key": article.event_key,
            "source_id": article.source_id,
            "source_name": article.source_name,
            "source_tier": article.source_tier,
            "category": article.category,
            "title": article.title,
            "summary": article.summary,
            "url": article.url,
            "canonical_url": article.canonical_url,
            "author": article.author,
            "published_at": to_iso(article.published_at),
            "discovered_at": to_iso(article.discovered_at),
            "score": article.score,
            "source_score": component_scores.get("source_score", 0),
            "novelty_score": component_scores.get("novelty_score", 0),
            "depth_score": component_scores.get("depth_score", 0),
            "landing_score": component_scores.get("landing_score", 0),
            "impact_score": component_scores.get("impact_score", 0),
            "why_important": article.why_important,
            "tags_json": json.dumps(article.tags, ensure_ascii=False),
            "signals_json": json.dumps(article.signals, ensure_ascii=False),
            "related_urls_json": json.dumps(article.related_urls, ensure_ascii=False),
            "raw_json": json.dumps(article.raw, ensure_ascii=False),
            "llm_score": article.llm_score,
            "llm_confidence": article.llm_confidence,
            "llm_reason": article.llm_reason,
            "recommended_action": article.recommended_action,
            "final_score": article.final_score or article.score,
            "llm_model": article.llm_model,
            "llm_scored_at": to_iso(article.llm_scored_at),
        }

    def _deserialize_article(self, row: sqlite3.Row) -> Article:
        article = Article(
            source_id=row["source_id"],
            source_name=row["source_name"],
            source_tier=row["source_tier"],
            source_weight=1.0,
            category=row["category"],
            title=row["title"],
            summary=row["summary"],
            url=row["url"],
            published_at=parse_datetime(row["published_at"]) or datetime.min,
            discovered_at=parse_datetime(row["discovered_at"]) or datetime.min,
            author=row["author"],
            tags=json.loads(row["tags_json"]),
            signals=json.loads(row["signals_json"]),
            related_urls=json.loads(row["related_urls_json"]),
            score=int(row["score"]),
            component_scores={
                "source_score": int(row["source_score"]),
                "novelty_score": int(row["novelty_score"]),
                "depth_score": int(row["depth_score"]),
                "landing_score": int(row["landing_score"]),
                "impact_score": int(row["impact_score"]),
            },
            why_important=row["why_important"],
            llm_score=int(row["llm_score"]) if row["llm_score"] is not None else None,
            llm_confidence=float(row["llm_confidence"]),
            llm_reason=row["llm_reason"],
            recommended_action=row["recommended_action"],
            llm_model=row["llm_model"],
            llm_scored_at=parse_datetime(row["llm_scored_at"]),
            final_score=int(row["final_score"] or row["score"]),
            raw=json.loads(row["raw_json"]),
            canonical_url=row["canonical_url"],
            fingerprint=row["fingerprint"],
            event_key=row["event_key"],
            id=row["id"],
        )
        return article
