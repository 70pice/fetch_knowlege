from __future__ import annotations

from collections import Counter

from .models import Article
from .utils import normalize_text

TIER_SCORES = {"primary": 30, "secondary": 20, "community": 10}

NOVELTY_KEYWORDS = {
    "launch": 4,
    "launched": 4,
    "introducing": 4,
    "introduce": 4,
    "release": 4,
    "released": 4,
    "new": 2,
    "model": 3,
    "models": 3,
    "agent": 4,
    "agents": 4,
    "benchmark": 4,
    "paper": 4,
    "research": 3,
    "open-source": 3,
    "open source": 3,
    "sdk": 3,
    "api": 3,
    "preview": 3,
    "beta": 2,
}

DEPTH_KEYWORDS = {
    "technical report": 5,
    "architecture": 4,
    "evaluation": 4,
    "benchmark": 4,
    "dataset": 3,
    "paper": 4,
    "training": 3,
    "inference": 3,
    "latency": 3,
    "throughput": 3,
    "code": 2,
    "github": 3,
    "open source": 3,
}

LANDING_KEYWORDS = {
    "github": 4,
    "repo": 3,
    "repository": 3,
    "sdk": 4,
    "api": 4,
    "docs": 3,
    "documentation": 3,
    "demo": 3,
    "try": 2,
    "available": 2,
    "download": 2,
}

IMPACT_KEYWORDS = {
    "developers": 3,
    "platform": 3,
    "production": 4,
    "enterprise": 2,
    "performance": 3,
    "cost": 3,
    "security": 4,
    "workflow": 2,
    "tooling": 3,
    "infra": 3,
    "infrastructure": 3,
}

MARKETING_KEYWORDS = {
    "webinar": 8,
    "register": 6,
    "event": 4,
    "summit": 5,
    "customer story": 6,
    "case study": 6,
    "partner": 4,
    "gartner": 4,
    "ebook": 8,
    "download the report": 10,
}

TAG_KEYWORDS = {
    "ai": {"model", "models", "llm", "agent", "agents", "inference", "training", "reasoning"},
    "research": {"paper", "arxiv", "benchmark", "dataset", "evaluation"},
    "devtools": {"sdk", "api", "developer", "tooling", "cli", "editor"},
    "infra": {"cloud", "kubernetes", "serverless", "database", "latency", "throughput", "cache"},
    "security": {"security", "identity", "auth", "vulnerability", "attack"},
    "frontend": {"react", "browser", "design", "ui", "frontend"},
}


def _keyword_score(text: str, rules: dict[str, int], limit: int) -> tuple[int, list[str]]:
    matched: Counter[str] = Counter()
    for phrase, value in rules.items():
        if phrase in text:
            matched[phrase] = value
    score = min(sum(matched.values()), limit)
    return score, list(matched.keys())


def infer_tags(article: Article) -> list[str]:
    text = normalize_text(f"{article.title} {article.summary}")
    tags = set(tag.lower() for tag in article.tags)
    tags.add(article.category.lower())
    for tag, keywords in TAG_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            tags.add(tag)
    return sorted(tag for tag in tags if tag)


def build_why_important(article: Article) -> str:
    bits = []
    if article.source_tier == "primary":
        bits.append("comes from a primary source")
    if "benchmark" in article.signals or "paper" in article.signals:
        bits.append("includes research or benchmark signals")
    if any(signal in article.signals for signal in {"api", "sdk", "github", "demo"}):
        bits.append("has clear follow-up artifacts to evaluate")
    if article.category in {"infra", "devtools"}:
        bits.append("can affect engineering workflow or platform choices")
    elif article.category in {"ai", "research"}:
        bits.append("may influence model, agent, or product direction")

    if not bits:
        bits.append("looks like a credible emerging technology update")

    return "This item " + "; ".join(bits[:3]) + "."


def score_article(article: Article) -> Article:
    text = normalize_text(f"{article.title} {article.summary}")

    source_score = TIER_SCORES.get(article.source_tier, 15) + int(round((article.source_weight - 1.0) * 10))
    novelty_score, novelty_hits = _keyword_score(text, NOVELTY_KEYWORDS, limit=20)
    depth_score, depth_hits = _keyword_score(text, DEPTH_KEYWORDS, limit=20)
    landing_score, landing_hits = _keyword_score(text, LANDING_KEYWORDS, limit=15)
    impact_score, impact_hits = _keyword_score(text, IMPACT_KEYWORDS, limit=15)
    marketing_penalty, _ = _keyword_score(text, MARKETING_KEYWORDS, limit=18)

    if article.category in {"ai", "research"}:
        impact_score = min(impact_score + 2, 15)
    if article.category in {"infra", "devtools"}:
        landing_score = min(landing_score + 1, 15)

    total = max(0, min(100, source_score + novelty_score + depth_score + landing_score + impact_score - marketing_penalty))

    article.score = total
    article.component_scores = {
        "source_score": source_score,
        "novelty_score": novelty_score,
        "depth_score": depth_score,
        "landing_score": landing_score,
        "impact_score": impact_score,
        "marketing_penalty": marketing_penalty,
    }
    article.signals = sorted(set(article.signals + novelty_hits + depth_hits + landing_hits + impact_hits))
    article.tags = infer_tags(article)
    article.why_important = build_why_important(article)
    article.final_score = total
    return article
