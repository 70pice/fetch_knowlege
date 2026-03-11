from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import run_daily, run_weekly


def build_parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--config", default="config/config.yaml", help="Unified YAML configuration path.")
    shared.add_argument("--db", default=None, help="Optional override for SQLite database path.")
    shared.add_argument("--output-dir", default=None, help="Optional override for report output directory.")

    parser = argparse.ArgumentParser(
        description="Tech Radar daily and weekly intelligence pipeline.",
        parents=[shared],
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    daily = subparsers.add_parser("daily", help="Fetch latest items and generate a daily report.", parents=[shared])
    daily.add_argument("--lookback-hours", type=int, default=None)
    daily.add_argument("--top-n", type=int, default=None)
    daily.add_argument("--timeout", type=int, default=None)

    weekly = subparsers.add_parser("weekly", help="Generate a weekly report from stored items.", parents=[shared])
    weekly.add_argument("--lookback-days", type=int, default=None)
    weekly.add_argument("--top-n", type=int, default=None)
    weekly.add_argument("--refresh", action="store_true", default=None, help="Refresh sources before generating the weekly report.")
    weekly.add_argument("--timeout", type=int, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "daily":
            result = run_daily(
                config_path=Path(args.config),
                db_path=Path(args.db) if args.db else None,
                output_dir=Path(args.output_dir) if args.output_dir else None,
                lookback_hours=args.lookback_hours,
                top_n=args.top_n,
                timeout=args.timeout,
            )
        else:
            result = run_weekly(
                config_path=Path(args.config),
                db_path=Path(args.db) if args.db else None,
                output_dir=Path(args.output_dir) if args.output_dir else None,
                lookback_days=args.lookback_days,
                top_n=args.top_n,
                refresh=args.refresh,
                timeout=args.timeout,
            )
    except Exception as exc:  # pragma: no cover
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
