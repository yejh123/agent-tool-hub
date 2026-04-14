"""CLI entry point for agent-tool-hub."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from agent_tool_hub.pipeline import DEFAULT_OUTPUT, print_stats, run_pipeline


def main() -> None:
    """Parse arguments and run the pipeline."""
    parser = argparse.ArgumentParser(
        prog="agent-tool-hub",
        description="Discover and catalog agent tools from GitHub",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output JSON file path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print item type/tier distribution after building",
    )
    parser.add_argument(
        "--extra-repos",
        type=str,
        default="extra-repos.txt",
        help="Path to extra-repos.txt file (default: extra-repos.txt)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Force full re-run, ignore all checkpoints",
    )
    parser.add_argument(
        "--cache-ttl",
        type=int,
        default=24,
        help="Cache TTL in hours (default: 24)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        items = asyncio.run(
            run_pipeline(
                output_path=args.output,
                extra_repos_path=args.extra_repos,
                no_cache=args.no_cache,
                cache_ttl=args.cache_ttl,
                verbose=args.verbose,
            )
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.stats:
        print_stats(items)


if __name__ == "__main__":
    main()
