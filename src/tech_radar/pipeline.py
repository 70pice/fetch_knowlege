from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path

from .config import load_app_config
from .fetchers import FetchError, fetch_source
from .llm import LLMRescoreResult, rescore_articles_with_llm
from .reporting import build_daily_report, build_weekly_report, render_markdown
from .scoring import score_article
from .storage import Storage
from .utils import now_utc


@dataclass(slots=True)
class SourceRunResult:
    source_id: str
    source_name: str
    status: str
    fetched: int = 0
    stored: int = 0
    error: str = ""


def _write_report(output_dir: Path, prefix: str, report: dict[str, object]) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = str(report["generated_at"]).replace(":", "-")
    json_path = output_dir / f"{prefix}-{stamp}.json"
    md_path = output_dir / f"{prefix}-{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


def refresh_database(
    config_path: str | Path | None = None,
    db_path: str | Path | None = None,
    lookback_hours: int | None = None,
    timeout: int | None = None,
) -> dict[str, object]:
    app_config = load_app_config(config_path)
    effective_db_path = Path(db_path) if db_path else Path(app_config.runtime.db)
    effective_lookback_hours = lookback_hours if lookback_hours is not None else app_config.runtime.daily.lookback_hours
    effective_timeout = timeout if timeout is not None else app_config.runtime.daily.timeout

    sources = app_config.sources
    llm_config = app_config.llm
    storage = Storage(effective_db_path)
    since = now_utc() - timedelta(hours=effective_lookback_hours)

    run_results: list[SourceRunResult] = []
    fetched_total = 0
    stored_total = 0
    all_articles = []

    for source in sources:
        try:
            fetched_articles = fetch_source(source, since=since, timeout=effective_timeout)
            scored_articles = [score_article(article) for article in fetched_articles]
            fetched_total += len(scored_articles)
            stored_total += len(scored_articles)
            all_articles.extend(scored_articles)
            run_results.append(
                SourceRunResult(
                    source_id=source.id,
                    source_name=source.name,
                    status="ok",
                    fetched=len(scored_articles),
                    stored=len(scored_articles),
                )
            )
        except FetchError as exc:
            run_results.append(
                SourceRunResult(
                    source_id=source.id,
                    source_name=source.name,
                    status="error",
                    error=str(exc),
                )
            )

    llm_result = LLMRescoreResult(status="disabled")
    if all_articles:
        llm_result = rescore_articles_with_llm(all_articles, llm_config)
        storage.upsert_articles(all_articles)

    return {
        "fetched_total": fetched_total,
        "stored_total": stored_total,
        "source_results": [asdict(result) for result in run_results],
        "llm_result": asdict(llm_result),
    }


def run_daily(
    config_path: str | Path | None = None,
    db_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    lookback_hours: int | None = None,
    top_n: int | None = None,
    timeout: int | None = None,
) -> dict[str, object]:
    app_config = load_app_config(config_path)
    effective_db_path = Path(db_path) if db_path else Path(app_config.runtime.db)
    effective_output_dir = Path(output_dir) if output_dir else Path(app_config.runtime.output_dir)
    effective_top_n = top_n if top_n is not None else app_config.runtime.daily.top_n

    refresh_result = refresh_database(
        config_path=config_path,
        db_path=effective_db_path,
        lookback_hours=lookback_hours,
        timeout=timeout,
    )
    generated_at = now_utc()
    storage = Storage(effective_db_path)
    articles = storage.get_articles(generated_at - timedelta(days=1), generated_at)
    report = build_daily_report(articles, generated_at=generated_at, top_n=effective_top_n)
    json_path, md_path = _write_report(effective_output_dir, "daily-report", report)

    return {
        "status": "ok",
        "command": "daily",
        "report_path": str(json_path),
        "markdown_path": str(md_path),
        "fetched_total": refresh_result["fetched_total"],
        "stored_total": refresh_result["stored_total"],
        "raw_item_count": report["summary"]["raw_item_count"],
        "deduped_item_count": report["summary"]["deduped_item_count"],
        "source_results": refresh_result["source_results"],
        "llm_result": refresh_result["llm_result"],
        "top_titles": [item["title"] for item in report["headlines"]],
    }


def run_weekly(
    config_path: str | Path | None = None,
    db_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    lookback_days: int | None = None,
    top_n: int | None = None,
    refresh: bool | None = None,
    timeout: int | None = None,
) -> dict[str, object]:
    app_config = load_app_config(config_path)
    effective_db_path = Path(db_path) if db_path else Path(app_config.runtime.db)
    effective_output_dir = Path(output_dir) if output_dir else Path(app_config.runtime.output_dir)
    effective_lookback_days = lookback_days if lookback_days is not None else app_config.runtime.weekly.lookback_days
    effective_top_n = top_n if top_n is not None else app_config.runtime.weekly.top_n
    effective_refresh = refresh if refresh is not None else app_config.runtime.weekly.refresh
    effective_timeout = timeout if timeout is not None else app_config.runtime.weekly.timeout

    refresh_result = {
        "fetched_total": 0,
        "stored_total": 0,
        "source_results": [],
        "llm_result": asdict(LLMRescoreResult(status="not_run")),
    }
    if effective_refresh:
        refresh_result = refresh_database(
            config_path=config_path,
            db_path=effective_db_path,
            lookback_hours=max(effective_lookback_days * 24, 36),
            timeout=effective_timeout,
        )

    generated_at = now_utc()
    storage = Storage(effective_db_path)
    articles = storage.get_articles(generated_at - timedelta(days=effective_lookback_days), generated_at)
    report = build_weekly_report(articles, generated_at=generated_at, top_n=effective_top_n)
    json_path, md_path = _write_report(effective_output_dir, "weekly-report", report)

    return {
        "status": "ok",
        "command": "weekly",
        "report_path": str(json_path),
        "markdown_path": str(md_path),
        "fetched_total": refresh_result["fetched_total"],
        "stored_total": refresh_result["stored_total"],
        "raw_item_count": report["summary"]["raw_item_count"],
        "deduped_item_count": report["summary"]["deduped_item_count"],
        "source_results": refresh_result["source_results"],
        "llm_result": refresh_result["llm_result"],
        "top_titles": [item["title"] for item in report["top_stories"]],
    }
