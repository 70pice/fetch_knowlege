import unittest
from datetime import UTC, datetime

from tech_radar.config import LLMConfig
from tech_radar.llm import (
    LLMJudgment,
    _extract_anthropic_text,
    _resolve_protocol,
    apply_llm_judgments,
)
from tech_radar.models import Article
from tech_radar.scoring import score_article


def _make_article(title: str, summary: str) -> Article:
    article = Article(
        source_id="openai-news",
        source_name="OpenAI News",
        source_tier="primary",
        source_weight=1.0,
        category="ai",
        title=title,
        summary=summary,
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        published_at=datetime(2026, 3, 10, 12, 0, tzinfo=UTC),
        discovered_at=datetime(2026, 3, 10, 12, 5, tzinfo=UTC),
    )
    article.finalize_identity()
    return score_article(article)


class LLMRescoreTests(unittest.TestCase):
    def test_apply_llm_judgments_updates_final_score_and_metadata(self) -> None:
        article = _make_article(
            "Introducing Agent SDK",
            "Technical report with docs, GitHub repo, and benchmark.",
        )

        applied = apply_llm_judgments(
            articles=[article],
            judgments={
                article.id: LLMJudgment(
                    id=article.id,
                    llm_score=92,
                    confidence=0.82,
                    reason="Strong primary-source launch with code and clear near-term adoption value.",
                    recommended_action="try_now",
                )
            },
            weight=0.5,
            model="gpt-5",
            scored_at=datetime(2026, 3, 11, 0, 0, tzinfo=UTC),
        )

        self.assertEqual(applied, 1)
        self.assertEqual(article.llm_score, 92)
        self.assertEqual(article.recommended_action, "try_now")
        self.assertEqual(article.llm_model, "gpt-5")
        self.assertGreater(article.final_score, article.score)

    def test_apply_llm_judgments_leaves_unmatched_items_on_heuristic_score(self) -> None:
        article = _make_article(
            "Storage Buckets for Model Artifacts",
            "New platform feature with docs and API access.",
        )

        applied = apply_llm_judgments(
            articles=[article],
            judgments={},
            weight=0.45,
            model="gpt-5",
            scored_at=datetime(2026, 3, 11, 0, 0, tzinfo=UTC),
        )

        self.assertEqual(applied, 0)
        self.assertEqual(article.final_score, article.score)

    def test_resolve_protocol_maps_supported_aliases(self) -> None:
        self.assertEqual(_resolve_protocol(LLMConfig(provider="gpt")), "openai_responses")
        self.assertEqual(_resolve_protocol(LLMConfig(provider="anthropic")), "anthropic_messages")
        self.assertEqual(_resolve_protocol(LLMConfig(provider="minimax")), "anthropic_messages")
        self.assertEqual(
            _resolve_protocol(LLMConfig(provider="custom", protocol="openai_responses")),
            "openai_responses",
        )

    def test_extract_anthropic_text_reads_first_text_block(self) -> None:
        body = {
            "content": [
                {"type": "thinking", "text": "ignored"},
                {"type": "text", "text": '{"items": []}'},
            ]
        }

        self.assertEqual(_extract_anthropic_text(body), '{"items": []}')


if __name__ == "__main__":
    unittest.main()
