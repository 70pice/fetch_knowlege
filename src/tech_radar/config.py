from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import SourceConfig


def default_config_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "config.yaml"


@dataclass(slots=True)
class LLMConfig:
    enabled: bool = False
    provider: str = "openai"
    protocol: str = ""
    model: str = "gpt-5"
    api_key_env: str = "OPENAI_API_KEY"
    base_url: str = "https://api.openai.com"
    max_output_tokens: int = 1200
    anthropic_version: str = "2023-06-01"
    timeout: int = 60
    max_candidates: int = 12
    max_batch_size: int = 6
    min_heuristic_score: int = 35
    weight: float = 0.45


@dataclass(slots=True)
class DailyConfig:
    lookback_hours: int = 36
    top_n: int = 15
    timeout: int = 20


@dataclass(slots=True)
class WeeklyConfig:
    lookback_days: int = 7
    top_n: int = 20
    timeout: int = 20
    refresh: bool = False


@dataclass(slots=True)
class RuntimeConfig:
    db: str = "data/tech_radar.db"
    output_dir: str = "outputs"
    daily: DailyConfig = field(default_factory=DailyConfig)
    weekly: WeeklyConfig = field(default_factory=WeeklyConfig)


@dataclass(slots=True)
class AppConfig:
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    sources: list[SourceConfig] = field(default_factory=list)


def load_app_config(path: str | Path | None = None) -> AppConfig:
    config_path = Path(path) if path else default_config_path()
    payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    runtime_payload = payload.get("runtime", {})
    daily_payload = runtime_payload.get("daily", {})
    weekly_payload = runtime_payload.get("weekly", {})
    llm_payload = payload.get("llm", {})
    sources_payload = payload.get("sources", [])

    runtime = RuntimeConfig(
        db=str(runtime_payload.get("db", "data/tech_radar.db")),
        output_dir=str(runtime_payload.get("output_dir", "outputs")),
        daily=DailyConfig(
            lookback_hours=int(daily_payload.get("lookback_hours", 36)),
            top_n=int(daily_payload.get("top_n", 15)),
            timeout=int(daily_payload.get("timeout", 20)),
        ),
        weekly=WeeklyConfig(
            lookback_days=int(weekly_payload.get("lookback_days", 7)),
            top_n=int(weekly_payload.get("top_n", 20)),
            timeout=int(weekly_payload.get("timeout", 20)),
            refresh=bool(weekly_payload.get("refresh", False)),
        ),
    )

    llm_provider = str(llm_payload.get("provider", "openai")).strip()
    llm_protocol = str(llm_payload.get("protocol", "")).strip() or _default_llm_protocol(llm_provider)
    llm_base_url = str(
        llm_payload.get("base_url", _default_llm_base_url(llm_provider, llm_protocol))
    ).rstrip("/")

    llm = LLMConfig(
        enabled=bool(llm_payload.get("enabled", False)),
        provider=llm_provider,
        protocol=llm_protocol,
        model=str(llm_payload.get("model", "gpt-5")),
        api_key_env=str(llm_payload.get("api_key_env", _default_llm_api_key_env(llm_provider, llm_protocol))),
        base_url=llm_base_url,
        max_output_tokens=max(64, int(llm_payload.get("max_output_tokens", 1200))),
        anthropic_version=str(llm_payload.get("anthropic_version", "2023-06-01")),
        timeout=int(llm_payload.get("timeout", 60)),
        max_candidates=int(llm_payload.get("max_candidates", 12)),
        max_batch_size=max(1, int(llm_payload.get("max_batch_size", 6))),
        min_heuristic_score=int(llm_payload.get("min_heuristic_score", 35)),
        weight=max(0.0, min(1.0, float(llm_payload.get("weight", 0.45)))),
    )

    sources: list[SourceConfig] = []
    for item in sources_payload:
        sources.append(
            SourceConfig(
                id=item["id"],
                name=item["name"],
                kind=item.get("kind", "feed"),
                url=item["url"],
                tier=item.get("tier", "secondary"),
                category=item.get("category", "general"),
                weight=float(item.get("weight", 1.0)),
                tags=list(item.get("tags", [])),
                max_items=int(item.get("max_items", 25)),
            )
        )

    return AppConfig(runtime=runtime, llm=llm, sources=sources)


def _default_llm_protocol(provider: str) -> str:
    normalized = provider.strip().lower()
    if normalized in {"anthropic", "claude", "minimax", "minmax"}:
        return "anthropic_messages"
    return "openai_responses"


def _default_llm_base_url(provider: str, protocol: str) -> str:
    normalized_provider = provider.strip().lower()
    normalized_protocol = protocol.strip().lower()

    if normalized_protocol == "anthropic_messages":
        if normalized_provider in {"minimax", "minmax"}:
            return "https://api.minimaxi.com/anthropic"
        return "https://api.anthropic.com"
    return "https://api.openai.com"


def _default_llm_api_key_env(provider: str, protocol: str) -> str:
    normalized_provider = provider.strip().lower()
    normalized_protocol = protocol.strip().lower()

    if normalized_provider in {"minimax", "minmax"}:
        return "MINIMAX_API_KEY"
    if normalized_protocol == "anthropic_messages" or normalized_provider in {"anthropic", "claude"}:
        return "ANTHROPIC_API_KEY"
    return "OPENAI_API_KEY"
