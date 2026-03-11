import unittest
from datetime import UTC, datetime

from tech_radar.models import Article
from tech_radar.reporting import build_daily_report
from tech_radar.scoring import score_article


def _make_article(title: str, url: str, source_name: str) -> Article:
    article = Article(
        source_id=source_name.lower().replace(" ", "-"),
        source_name=source_name,
        source_tier="primary",
        source_weight=1.0,
        category="ai",
        title=title,
        summary="Technical report with docs and benchmark.",
        url=url,
        published_at=datetime(2026, 3, 10, 12, 0, tzinfo=UTC),
        discovered_at=datetime(2026, 3, 10, 12, 5, tzinfo=UTC),
    )
    article.finalize_identity()
    return score_article(article)


class ReportingTests(unittest.TestCase):
    def test_daily_report_dedupes_similar_titles(self) -> None:
        article_one = _make_article("Introducing Agent SDK for browser automation", "https://example.com/1", "OpenAI News")
        article_two = _make_article("Introducing Agent SDK for browser automation today", "https://example.com/2", "Info Source")

        report = build_daily_report([article_one, article_two], generated_at=datetime(2026, 3, 11, 0, 0, tzinfo=UTC))

        self.assertEqual(report["summary"]["raw_item_count"], 2)
        self.assertEqual(report["summary"]["deduped_item_count"], 1)
        self.assertEqual(report["headlines"][0]["duplicate_count"], 2)


if __name__ == "__main__":
    unittest.main()
