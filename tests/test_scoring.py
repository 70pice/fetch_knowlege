import unittest
from datetime import UTC, datetime

from tech_radar.models import Article
from tech_radar.scoring import score_article


class ScoringTests(unittest.TestCase):
    def test_score_article_rewards_primary_and_actionable_signals(self) -> None:
        article = Article(
            source_id="openai-news",
            source_name="OpenAI News",
            source_tier="primary",
            source_weight=1.0,
            category="ai",
            title="Introducing a new agent SDK and benchmark",
            summary="Technical report with GitHub repo, API docs, and demo.",
            url="https://example.com/openai/agent-sdk",
            published_at=datetime(2026, 3, 10, 12, 0, tzinfo=UTC),
            discovered_at=datetime(2026, 3, 10, 12, 30, tzinfo=UTC),
        )
        article.finalize_identity()

        scored = score_article(article)

        self.assertGreaterEqual(scored.score, 50)
        self.assertIn("api", scored.signals)
        self.assertIn("github", scored.signals)
        self.assertIn("ai", scored.tags)


if __name__ == "__main__":
    unittest.main()
