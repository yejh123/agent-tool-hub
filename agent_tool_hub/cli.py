"""Click-based CLI for agent-tool-hub.

Subcommands:
  * ``build <type>`` — build a single type catalog
  * ``build-all``    — build all six type catalogs in one shared-fetch run
  * ``stats <type>`` — print quality-tier histogram over an already-built catalog

Type arguments are the stringified values of ``AgentExtensionType``
(skill, subagent, command, plugin, hook, mcp_server).
"""

import asyncio
import json
from pathlib import Path

import click

from agent_tool_hub.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_CACHE_TTL_HOURS,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEEDS_PATH,
    LOG_DIR,
    QUALITY_TIERS,
    PipelineConfig,
)
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.pipeline import build_catalogs
from agent_tool_hub.utils.logging import setup_logging

BUILDABLE_TYPES: list[AgentExtensionType] = list(AgentExtensionType)

TYPE_CHOICES = [t.value for t in BUILDABLE_TYPES]


def _shared_options(command: click.Command) -> click.Command:
    """Attach shared ``--output-dir / --seeds / ...`` options to a command."""
    options = [
        click.option(
            "--output-dir",
            type=click.Path(file_okay=False, path_type=Path),
            default=DEFAULT_OUTPUT_DIR,
            show_default=True,
            help="Directory for agent-<type>.json files.",
        ),
        click.option(
            "--seeds",
            type=click.Path(dir_okay=False, path_type=Path),
            default=DEFAULT_SEEDS_PATH,
            show_default=True,
            help="Path to awesome-seeds.yaml.",
        ),
        click.option(
            "--cache-dir",
            type=click.Path(file_okay=False, path_type=Path),
            default=DEFAULT_CACHE_DIR,
            show_default=True,
            help="Directory for intermediate checkpoints.",
        ),
        click.option(
            "--cache-ttl",
            type=int,
            default=DEFAULT_CACHE_TTL_HOURS,
            show_default=True,
            help="Cache TTL in hours.",
        ),
        click.option(
            "--no-cache",
            is_flag=True,
            default=False,
            help="Ignore cached shared artifacts and refetch from GitHub.",
        ),
        click.option(
            "--stats",
            is_flag=True,
            default=False,
            help="Print a quality-tier histogram after each type finishes.",
        ),
        click.option(
            "--log-file",
            type=click.Path(dir_okay=False, path_type=Path),
            default=None,
            help="Write log output to this exact path instead of the default logs/ directory.",
        ),
        click.option(
            "--use-clones",
            is_flag=True,
            default=False,
            help="Clone repos that yielded items locally (via git) and route enrichment "
            "file reads through local clones. Uses ~10-15 GB disk; dodges API rate limits.",
        ),
        click.option("-v", "--verbose", is_flag=True, default=False, help="Enable debug logging."),
    ]
    for option in reversed(options):
        command = option(command)
    return command


def _pct(numerator: int, denominator: int) -> str:
    """Format a percentage string like '85.2%'."""
    if denominator == 0:
        return "  n/a"
    return f"{numerator / denominator * 100:5.1f}%"


def _stat_line(label: str, count: int, total: int) -> str:
    """Format a single stat line: label, count/total, percentage."""
    return f"    {label:<30} {count:>5} / {total}  {_pct(count, total)}"


def _print_type_stats(
    item_type: AgentExtensionType,
    items: list[AgentExtensionItem],
) -> None:
    """Print a comprehensive summary report for one catalog type."""
    click.echo(f"\n{'=' * 60}")
    click.echo(f"  [{item_type.value}]  {len(items)} items")
    click.echo(f"{'=' * 60}")
    if not items:
        click.echo("  (no items)")
        return
    total = len(items)

    # -- Description coverage --
    has_desc = sum(1 for i in items if i.description)
    has_readme = sum(1 for i in items if i.readme_description)
    has_fm = sum(1 for i in items if i.item_metadata)
    has_any = sum(1 for i in items if i.description or i.readme_description)
    click.echo("\n  Description Coverage")
    click.echo(_stat_line("per-item (metadata)", has_desc, total))
    click.echo(_stat_line("readme_description", has_readme, total))
    click.echo(_stat_line("item_metadata populated", has_fm, total))
    click.echo(_stat_line("any description", has_any, total))

    # -- Validation --
    valid = sum(1 for i in items if i.is_valid)
    click.echo("\n  Validation")
    click.echo(_stat_line("valid", valid, total))
    if valid < total:
        error_counts: dict[str, int] = {}
        for i in items:
            if not i.is_valid:
                for err in i.validation_errors:
                    error_counts[err] = error_counts.get(err, 0) + 1
        for reason, count in sorted(error_counts.items(), key=lambda x: -x[1]):
            click.echo(f"      {reason:<38} {count:>3}")

    # -- Repo diversity --
    repos = len({i.repo_full_name for i in items})
    authors = len({i.author for i in items})
    click.echo("\n  Sources")
    click.echo(f"    unique repos                   {repos:>5}")
    click.echo(f"    unique authors                 {authors:>5}")

    # -- Quality tiers --
    scores = [i.quality_score for i in items]
    lo, hi = min(scores), max(scores)
    avg = sum(scores) / total
    click.echo(f"\n  Quality  (min={lo:.1f}  mean={avg:.1f}  max={hi:.1f})")
    tier_counts = {label: 0 for label, _ in QUALITY_TIERS}
    for item in items:
        for label, cutoff in QUALITY_TIERS:
            if item.quality_score >= cutoff:
                tier_counts[label] += 1
                break
    for label, _ in QUALITY_TIERS:
        n = tier_counts[label]
        bar = "#" * (n * 30 // total) if total > 0 else ""
        click.echo(f"    {label:<22} {n:>5}  {bar}")


@click.group()
def main() -> None:
    """agent-tool-hub — discover and catalog agent tools from GitHub."""


@main.command("build")
@click.argument("item_type", type=click.Choice(TYPE_CHOICES, case_sensitive=False))
@_shared_options
def build_catalog_cmd(
    item_type: str,
    output_dir: Path,
    seeds: Path,
    cache_dir: Path,
    cache_ttl: int,
    no_cache: bool,
    verbose: bool,
    stats: bool,
    log_file: Path | None,
    use_clones: bool,
) -> None:
    """Build a single <type> catalog."""
    setup_logging(verbose=verbose, log_dir=LOG_DIR, log_file=log_file)
    selected = AgentExtensionType(item_type)
    config = PipelineConfig(
        seeds_path=seeds,
        output_dir=output_dir,
        cache_dir=cache_dir,
        ttl_hours=cache_ttl,
        no_cache=no_cache,
        use_clones=use_clones,
    )
    results = asyncio.run(build_catalogs(types=[selected], config=config))
    if stats:
        _print_type_stats(selected, results.get(selected, []))


@main.command("build-all")
@_shared_options
def build_all_catalogs_cmd(
    output_dir: Path,
    seeds: Path,
    cache_dir: Path,
    cache_ttl: int,
    no_cache: bool,
    verbose: bool,
    stats: bool,
    log_file: Path | None,
    use_clones: bool,
) -> None:
    """Build catalogs for all six types in one shared-fetch run."""
    setup_logging(verbose=verbose, log_dir=LOG_DIR, log_file=log_file)
    config = PipelineConfig(
        seeds_path=seeds,
        output_dir=output_dir,
        cache_dir=cache_dir,
        ttl_hours=cache_ttl,
        no_cache=no_cache,
        use_clones=use_clones,
    )
    results = asyncio.run(build_catalogs(types=BUILDABLE_TYPES, config=config))
    if stats:
        for t in BUILDABLE_TYPES:
            _print_type_stats(t, results.get(t, []))


@main.command("stats")
@click.argument("item_type", type=click.Choice(TYPE_CHOICES, case_sensitive=False))
@click.option(
    "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=DEFAULT_OUTPUT_DIR,
    show_default=True,
    help="Directory containing agent-<type>.json files.",
)
def stats_cmd(item_type: str, output_dir: Path) -> None:
    """Print a quality-tier histogram over a previously built catalog."""
    selected = AgentExtensionType(item_type)
    catalog_path = output_dir / f"agent-{selected.value}.json"
    if not catalog_path.exists():
        raise click.ClickException(f"Catalog not found: {catalog_path}")
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    items = [AgentExtensionItem.model_validate(raw) for raw in data.get("items", [])]
    _print_type_stats(selected, items)


if __name__ == "__main__":
    main()
