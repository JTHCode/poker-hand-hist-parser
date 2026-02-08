from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .models import ParseConfig
from .parser import parse_files


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command != "parse":
        parser.print_help()
        return 2

    input_paths = _resolve_input_paths(args.inputs)
    if not input_paths:
        print("No input files found.", file=sys.stderr)
        return 2

    output_path = Path(args.output)
    errors_path = Path(args.errors) if args.errors else Path(f"{args.output}.errors.jsonl")

    config = ParseConfig(
        input_paths=input_paths,
        output_path=output_path,
        output_format=args.format,
        errors_path=errors_path,
        hero_name=args.hero_name,
        hero_seat=args.hero_seat,
        site_name=args.site_name,
        network_name=args.network_name,
        currency=args.currency,
        spec_version="1.4.7",
        internal_version="1.0.0",
        show_progress=not args.no_progress,
        progress_update_interval_seconds=args.progress_interval,
    )

    summary = parse_files(input_paths, config)

    print(f"files_processed: {summary.files_processed}")
    print(f"hands_seen: {summary.hands_seen}")
    print(f"hands_written: {summary.hands_written}")
    print(f"hands_failed: {summary.hands_failed}")
    if summary.error_counts:
        print("error_counts:")
        for code in sorted(summary.error_counts):
            print(f"  {code}: {summary.error_counts[code]}")
    if summary.warnings:
        print("warnings:")
        for warning in summary.warnings:
            print(f"  {warning}")
    print(f"output: {output_path}")
    print(f"errors: {errors_path}")

    return 0 if summary.hands_written > 0 else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m poker_parser",
        description="Parse WPN hand history text into OHH JSON output.",
    )
    subparsers = parser.add_subparsers(dest="command")

    parse_parser = subparsers.add_parser("parse", help="Parse one or more input files.")
    parse_parser.add_argument("inputs", nargs="+", help="Input hand history files.")
    parse_parser.add_argument("--output", required=True, help="Output file path.")
    parse_parser.add_argument(
        "--format",
        choices=("jsonl", "ohh", "json"),
        default="jsonl",
        help="Output format.",
    )
    parse_parser.add_argument("--hero-name", help="Hero player name override.")
    parse_parser.add_argument("--hero-seat", type=int, help="Hero seat override.")
    parse_parser.add_argument("--site-name", help="Site name override.")
    parse_parser.add_argument("--network-name", help="Network name override.")
    parse_parser.add_argument("--currency", help="ISO 4217 currency code.")
    parse_parser.add_argument(
        "--errors",
        help="Error JSONL path (default: <output>.errors.jsonl).",
    )
    parse_parser.add_argument(
        "--no-progress",
        action="store_true",
        help="Disable live progress output.",
    )
    parse_parser.add_argument(
        "--progress-interval",
        type=float,
        default=0.5,
        help="Progress refresh interval in seconds (default: 0.5).",
    )
    return parser


def _resolve_input_paths(inputs: list[str]) -> list[Path]:
    paths: list[Path] = []
    for raw in inputs:
        candidate = Path(raw)
        if candidate.is_file():
            paths.append(candidate)
            continue
        if candidate.is_dir():
            for child in sorted(candidate.iterdir()):
                if child.is_file():
                    paths.append(child)
            continue
    return paths
