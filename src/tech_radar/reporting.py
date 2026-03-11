from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .models import Article
from .utils import title_tokens, to_iso


@dataclass(slots=True)
class Cluster:
    primary: Article
    related: list[Article]

    @property
    def size(self) -> int:
        return 1 + len(self.related)

    @property
    def sources(self) -> list[str]:
        names = {self.primary.source_name, *(item.source_name for item in self.related)}
        return sorted(names)

    @property
    def related_urls(self) -> list[str]:
        urls = {self.primary.url, *(item.url for item in self.related)}
        urls.update(self.primary.related_urls)
        for item in self.related:
            urls.update(item.related_urls)
        return sorted(url for url in urls if url)


def _rank_score(article: Article) -> int:
    return article.final_score or article.score


def _fallback_action(article: Article) -> str:
    if any(signal in article.signals for signal in {"api", "sdk", "github", "demo"}):
        return "try_now"
    if article.category in {"research", "ai"}:
        return "watch"
    return "assess"


def title_similarity(left: str, right: str) -> float:
    left_tokens = set(title_tokens(left))
    right_tokens = set(title_tokens(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def cluster_articles(articles: list[Article], similarity_threshold: float = 0.72) -> list[Cluster]:
    ordered = sorted(articles, key=lambda item: (_rank_score(item), item.published_at), reverse=True)
    clusters: list[Cluster] = []
    for article in ordered:
        matched_cluster: Cluster | None = None
        for cluster in clusters:
            primary = cluster.primary
            if article.canonical_url == primary.canonical_url:
                matched_cluster = cluster
                break
            if article.event_key == primary.event_key and title_similarity(article.title, primary.title) >= 0.55:
                matched_cluster = cluster
                break
            if title_similarity(article.title, primary.title) >= similarity_threshold:
                matched_cluster = cluster
                break
        if matched_cluster is None:
            clusters.append(Cluster(primary=article, related=[]))
        else:
            matched_cluster.related.append(article)
    return clusters


def select_diverse_clusters(
    clusters: list[Cluster],
    limit: int,
    max_per_category: int,
    max_per_source: int,
) -> list[Cluster]:
    selected: list[Cluster] = []
    category_counts: dict[str, int] = defaultdict(int)
    source_counts: dict[str, int] = defaultdict(int)

    for cluster in clusters:
        category = cluster.primary.category
        source = cluster.primary.source_name
        if category_counts[category] >= max_per_category:
            continue
        if source_counts[source] >= max_per_source:
            continue
        selected.append(cluster)
        category_counts[category] += 1
        source_counts[source] += 1
        if len(selected) >= limit:
            return selected

    for cluster in clusters:
        if cluster in selected:
            continue
        selected.append(cluster)
        if len(selected) >= limit:
            break

    return selected


def _serialize_cluster(cluster: Cluster) -> dict[str, object]:
    item = cluster.primary
    return {
        "title": item.title,
        "category": item.category,
        "score": _rank_score(item),
        "heuristic_score": item.score,
        "llm_score": item.llm_score,
        "llm_confidence": item.llm_confidence,
        "llm_reason": item.llm_reason,
        "llm_model": item.llm_model,
        "published_at": to_iso(item.published_at),
        "source_name": item.source_name,
        "source_tier": item.source_tier,
        "summary": item.summary,
        "why_important": item.why_important,
        "url": item.url,
        "tags": item.tags,
        "signals": item.signals,
        "recommended_action": item.recommended_action or _fallback_action(item),
        "component_scores": item.component_scores,
        "duplicate_count": cluster.size,
        "sources": cluster.sources,
        "related_urls": cluster.related_urls,
    }


def build_daily_report(
    articles: list[Article],
    generated_at: datetime,
    top_n: int = 15,
) -> dict[str, object]:
    clusters = cluster_articles(articles)
    top_clusters = select_diverse_clusters(clusters, limit=top_n, max_per_category=5, max_per_source=3)
    category_counts: dict[str, int] = defaultdict(int)
    for cluster in top_clusters:
        category_counts[cluster.primary.category] += 1

    return {
        "report_type": "daily",
        "generated_at": to_iso(generated_at),
        "window_days": 1,
        "summary": {
            "raw_item_count": len(articles),
            "deduped_item_count": len(clusters),
            "top_item_count": len(top_clusters),
            "category_counts": dict(sorted(category_counts.items())),
        },
        "headlines": [_serialize_cluster(cluster) for cluster in top_clusters[:5]],
        "items": [_serialize_cluster(cluster) for cluster in top_clusters],
    }


def build_weekly_report(
    articles: list[Article],
    generated_at: datetime,
    top_n: int = 20,
) -> dict[str, object]:
    clusters = cluster_articles(articles)
    top_clusters = select_diverse_clusters(clusters, limit=top_n, max_per_category=4, max_per_source=3)
    top_stories = select_diverse_clusters(clusters, limit=5, max_per_category=2, max_per_source=2)

    categories: dict[str, list[dict[str, object]]] = defaultdict(list)
    worth_trying: list[dict[str, object]] = []
    watchlist: list[dict[str, object]] = []

    for cluster in top_clusters:
        serialized = _serialize_cluster(cluster)
        categories[cluster.primary.category].append(serialized)
        if serialized["recommended_action"] == "try_now":
            worth_trying.append(serialized)
        if cluster.primary.component_scores.get("novelty_score", 0) >= 8 and cluster.primary.component_scores.get("landing_score", 0) < 6:
            watchlist.append(serialized)

    actions = []
    for cluster in top_clusters[:5]:
        item = cluster.primary
        actions.append(
            {
                "title": item.title,
                "recommended_action": item.recommended_action or _fallback_action(item),
                "llm_reason": item.llm_reason,
                "url": item.url,
            }
        )

    return {
        "report_type": "weekly",
        "generated_at": to_iso(generated_at),
        "window_days": 7,
        "summary": {
            "raw_item_count": len(articles),
            "deduped_item_count": len(clusters),
            "top_item_count": len(top_clusters),
        },
        "top_stories": [_serialize_cluster(cluster) for cluster in top_stories],
        "by_category": [
            {"category": category, "items": items[:5]}
            for category, items in sorted(categories.items())
        ],
        "worth_trying": worth_trying[:5],
        "watchlist": watchlist[:5],
        "recommended_actions": actions,
    }


def render_markdown(report: dict[str, object]) -> str:
    lines = [
        f"# {str(report['report_type']).title()} Tech Radar",
        "",
        f"Generated at: {report['generated_at']}",
        "",
    ]

    summary = report.get("summary", {})
    lines.extend(
        [
            f"- Raw items: {summary.get('raw_item_count', 0)}",
            f"- Deduped items: {summary.get('deduped_item_count', 0)}",
            f"- Top items: {summary.get('top_item_count', 0)}",
            "",
            "## Headlines",
            "",
        ]
    )

    headlines = report.get("headlines") or report.get("top_stories") or []
    for item in headlines:
        lines.append(f"- [{item['title']}]({item['url']}) ({item['source_name']}, score {item['score']})")
        lines.append(f"  - {item['why_important']}")
        if item.get("llm_reason"):
            lines.append(f"  - LLM: {item['llm_reason']}")

    if report["report_type"] == "weekly":
        lines.extend(["", "## Recommended Actions", ""])
        for action in report.get("recommended_actions", []):
            lines.append(f"- {action['title']}: {action['recommended_action']}")
            if action.get("llm_reason"):
                lines.append(f"  - {action['llm_reason']}")

    lines.append("")
    return "\n".join(lines)
