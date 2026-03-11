from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import LLMConfig
from .models import Article
from .utils import now_utc, strip_html, to_iso

OPENAI_SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "llm_score": {"type": "integer", "minimum": 0, "maximum": 100},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "reason": {"type": "string"},
                    "recommended_action": {
                        "type": "string",
                        "enum": ["try_now", "watch", "ignore"],
                    },
                },
                "required": ["id", "llm_score", "confidence", "reason", "recommended_action"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

OPENAI_INSTRUCTIONS = """
You are a technology intelligence analyst scoring emerging technology updates for a startup team.
Evaluate each candidate with a skeptical, high-signal lens.

Weight these factors:
1. Novelty: Is there a genuinely new model, technique, product, API, benchmark, or engineering capability?
2. Depth: Does the item include technical evidence such as benchmarks, technical reports, architecture notes, papers, code, or docs?
3. Actionability: Can the team try it, integrate it, benchmark it, or learn from it soon?
4. Strategic relevance: Could it influence product direction, engineering efficiency, infrastructure choices, or market positioning?
5. Source quality: Prefer primary sources and original artifacts. Penalize hype, marketing spin, or thin announcements.

Scoring rubric:
- 0-29: low-signal or mostly marketing
- 30-49: mildly interesting, but weak evidence or low relevance
- 50-69: useful and worth noting
- 70-84: high-signal, likely worth discussing or testing
- 85-100: exceptional, immediate attention

Choose recommended_action:
- try_now: actionable enough for a quick test, PoC, or deeper evaluation
- watch: important to track, but not yet ready for action
- ignore: low-signal or not relevant enough right now

Return concise reasons that mention the strongest deciding factor.
"""

JSON_OUTPUT_INSTRUCTIONS = """
Return JSON only. Do not wrap it in Markdown fences.
The JSON must match this schema:
{
  "items": [
    {
      "id": "string",
      "llm_score": 0,
      "confidence": 0.0,
      "reason": "string",
      "recommended_action": "try_now|watch|ignore"
    }
  ]
}
"""


class LLMError(RuntimeError):
    pass


@dataclass(slots=True)
class LLMJudgment:
    id: str
    llm_score: int
    confidence: float
    reason: str
    recommended_action: str


@dataclass(slots=True)
class LLMRescoreResult:
    status: str
    candidates: int = 0
    rescored: int = 0
    model: str = ""
    error: str = ""


def rescore_articles_with_llm(articles: list[Article], config: LLMConfig) -> LLMRescoreResult:
    if not config.enabled:
        return LLMRescoreResult(status="disabled")

    protocol = _resolve_protocol(config)
    if protocol is None:
        supported = ", ".join(sorted(_SUPPORTED_PROTOCOLS))
        return LLMRescoreResult(
            status="unsupported_provider",
            error=f"Unsupported provider/protocol: {config.provider}/{config.protocol}. Supported protocols: {supported}",
        )

    api_key = os.getenv(config.api_key_env, "").strip()
    if not api_key:
        return LLMRescoreResult(
            status="missing_api_key",
            model=config.model,
            error=f"Set environment variable {config.api_key_env} to enable LLM rescoring.",
        )

    candidates = [
        article
        for article in sorted(articles, key=lambda item: (item.score, item.published_at), reverse=True)
        if article.score >= config.min_heuristic_score
    ][: config.max_candidates]

    if not candidates:
        return LLMRescoreResult(status="no_candidates", model=config.model)

    judgments: dict[str, LLMJudgment] = {}
    try:
        for batch in _chunked(candidates, config.max_batch_size):
            judgments.update(_score_batch(batch, config, api_key, protocol))
    except LLMError as exc:
        return LLMRescoreResult(
            status="error",
            candidates=len(candidates),
            model=config.model,
            error=str(exc),
        )

    rescored = apply_llm_judgments(
        articles=articles,
        judgments=judgments,
        weight=config.weight,
        model=config.model,
        scored_at=now_utc(),
    )
    return LLMRescoreResult(
        status="ok",
        candidates=len(candidates),
        rescored=rescored,
        model=config.model,
    )


def apply_llm_judgments(
    articles: list[Article],
    judgments: dict[str, LLMJudgment],
    weight: float,
    model: str,
    scored_at: datetime,
) -> int:
    applied = 0
    article_map = {article.id: article for article in articles}

    for article in articles:
        if not article.final_score:
            article.final_score = article.score

    for article_id, judgment in judgments.items():
        article = article_map.get(article_id)
        if article is None:
            continue

        llm_score = max(0, min(100, int(judgment.llm_score)))
        confidence = max(0.0, min(1.0, float(judgment.confidence)))
        article.llm_score = llm_score
        article.llm_confidence = confidence
        article.llm_reason = strip_html(judgment.reason, limit=280)
        article.recommended_action = judgment.recommended_action
        article.llm_model = model
        article.llm_scored_at = scored_at
        article.final_score = int(round(article.score * (1.0 - weight) + llm_score * weight))
        applied += 1

    return applied


def _score_batch(
    batch: list[Article], config: LLMConfig, api_key: str, protocol: str
) -> dict[str, LLMJudgment]:
    if protocol == "openai_responses":
        return _score_batch_openai_responses(batch, config, api_key)
    if protocol == "anthropic_messages":
        return _score_batch_anthropic_messages(batch, config, api_key)
    raise LLMError(f"Unsupported protocol: {protocol}")


def _score_batch_openai_responses(
    batch: list[Article], config: LLMConfig, api_key: str
) -> dict[str, LLMJudgment]:
    payload = {
        "model": config.model,
        "instructions": OPENAI_INSTRUCTIONS.strip(),
        "input": _serialize_candidates(batch),
        "store": False,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "tech_radar_llm_scores",
                "schema": OPENAI_SCORE_SCHEMA,
                "strict": True,
            }
        },
    }

    endpoint = f"{config.base_url}/v1/responses"
    body = _post_json(
        endpoint=endpoint,
        payload=payload,
        timeout=config.timeout,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        service_name="OpenAI-compatible API",
    )

    output_text = _extract_output_text(body)
    return _parse_judgments(output_text)


def _score_batch_anthropic_messages(
    batch: list[Article], config: LLMConfig, api_key: str
) -> dict[str, LLMJudgment]:
    payload = {
        "model": config.model,
        "system": "\n\n".join([OPENAI_INSTRUCTIONS.strip(), JSON_OUTPUT_INSTRUCTIONS.strip()]),
        "max_tokens": config.max_output_tokens,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Score these candidates and return JSON only.\n"
                        f"{_serialize_candidates(batch)}",
                    }
                ],
            }
        ],
    }

    endpoint = f"{config.base_url}/v1/messages"
    body = _post_json(
        endpoint=endpoint,
        payload=payload,
        timeout=config.timeout,
        headers={
            "x-api-key": api_key,
            "anthropic-version": config.anthropic_version,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        service_name="Anthropic-compatible API",
    )

    output_text = _extract_anthropic_text(body)
    return _parse_judgments(output_text)


def _serialize_candidates(batch: list[Article]) -> str:
    return json.dumps(
        {
            "candidates": [
                {
                    "id": article.id,
                    "title": article.title,
                    "summary": article.summary,
                    "source_name": article.source_name,
                    "source_tier": article.source_tier,
                    "category": article.category,
                    "published_at": to_iso(article.published_at),
                    "heuristic_score": article.score,
                    "component_scores": article.component_scores,
                    "signals": article.signals,
                    "tags": article.tags,
                }
                for article in batch
            ]
        },
        ensure_ascii=False,
    )


def _post_json(
    endpoint: str,
    payload: dict[str, object],
    timeout: int,
    headers: dict[str, str],
    service_name: str,
) -> dict[str, object]:
    request = Request(
        endpoint,
        method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LLMError(f"{service_name} HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise LLMError(f"{service_name} network error: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise LLMError(f"{service_name} response was not valid JSON.") from exc


def _parse_judgments(output_text: str) -> dict[str, LLMJudgment]:
    try:
        parsed = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Structured output was not valid JSON: {output_text[:200]}") from exc

    judgments: dict[str, LLMJudgment] = {}
    for item in parsed.get("items", []):
        judgment = LLMJudgment(
            id=str(item["id"]),
            llm_score=int(item["llm_score"]),
            confidence=float(item["confidence"]),
            reason=str(item["reason"]),
            recommended_action=str(item["recommended_action"]),
        )
        judgments[judgment.id] = judgment

    return judgments


def _extract_anthropic_text(body: dict[str, object]) -> str:
    content = body.get("content", [])
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") != "text":
                continue
            text = str(block.get("text", "")).strip()
            if text:
                return text
    raise LLMError("Anthropic-compatible response did not contain text output.")


def _extract_output_text(body: dict[str, object]) -> str:
    output = body.get("output", [])
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "message":
                continue
            content = item.get("content", [])
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") not in {"output_text", "text"}:
                    continue
                text = str(block.get("text", "")).strip()
                if text:
                    return text

    output_text = str(body.get("output_text", "")).strip()
    if output_text:
        return output_text

    raise LLMError("OpenAI response did not contain structured output text.")


def _chunked(items: list[Article], size: int) -> list[list[Article]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


_SUPPORTED_PROTOCOLS = {"openai_responses", "anthropic_messages"}
_PROVIDER_PROTOCOL_ALIASES = {
    "openai": "openai_responses",
    "gpt": "openai_responses",
    "anthropic": "anthropic_messages",
    "claude": "anthropic_messages",
    "minimax": "anthropic_messages",
    "minmax": "anthropic_messages",
}


def _resolve_protocol(config: LLMConfig) -> str | None:
    protocol = config.protocol.strip().lower()
    if protocol in _SUPPORTED_PROTOCOLS:
        return protocol

    provider = config.provider.strip().lower()
    if provider in _PROVIDER_PROTOCOL_ALIASES:
        return _PROVIDER_PROTOCOL_ALIASES[provider]

    return None
