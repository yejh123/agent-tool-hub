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
    QUALITY_TIERS,
)
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.pipeline import build_types
from agent_tool_hub.utils import setup_logging

BUILDABLE_TYPES: list[AgentExtensionType] = [
    AgentExtensionType.SKILL,
    AgentExtensionType.SUBAGENT,
    AgentExtensionType.COMMAND,
    AgentExtensionType.PLUGIN,
    AgentExtensionType.HOOK,
    AgentExtensionType.MCP_SERVER,
]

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
            "--enrich-descriptions",
            is_flag=True,
            default=False,
            help=(
                "Fetch per-item markdown frontmatter to get per-skill/agent "
                "names and descriptions. Adds one API call per item "
                "(skill/subagent/command/plugin only)."
            ),
        ),
        click.option(
            "-v",
            "--verbose",
            is_flag=True,
            default=False,
            help="Enable debug logging.",
        ),
        click.option(
            "--stats",
            is_flag=True,
            default=False,
            help="Print a quality-tier histogram after each type finishes.",
        ),
    ]
    for option in reversed(options):
        command = option(command)
    return command


def _print_stats(item_type: AgentExtensionType, items: list[AgentExtensionItem]) -> None:
    """Print a simple histogram of quality-tier counts."""
    click.echo(f"\n[{item_type.value}] quality breakdown ({len(items)} items):")
    if not items:
        click.echo("  (no items)")
        return
    tier_counts = {label: 0 for label, _ in QUALITY_TIERS}
    for item in items:
        for label, cutoff in QUALITY_TIERS:
            if item.quality_score >= cutoff:
                tier_counts[label] += 1
                break
    for label, _ in QUALITY_TIERS:
        click.echo(f"  {label:<22} {tier_counts[label]:>5}")


@click.group()
def main() -> None:
    """agent-tool-hub — discover and catalog agent tools from GitHub."""


@main.command("build")
@click.argument("item_type", type=click.Choice(TYPE_CHOICES, case_sensitive=False))
@_shared_options
def build_cmd(
    item_type: str,
    output_dir: Path,
    seeds: Path,
    cache_dir: Path,
    cache_ttl: int,
    no_cache: bool,
    enrich_descriptions: bool,
    verbose: bool,
    stats: bool,
) -> None:
    """Build a single <type> catalog."""
    setup_logging(verbose=verbose)
    selected = AgentExtensionType(item_type)
    results = asyncio.run(
        build_types(
            types=[selected],
            seeds_path=seeds,
            output_dir=output_dir,
            cache_dir=cache_dir,
            ttl_hours=cache_ttl,
            no_cache=no_cache,
            enrich_descriptions=enrich_descriptions,
        )
    )
    if stats:
        _print_stats(selected, results.get(selected, []))


@main.command("build-all")
@_shared_options
def build_all_cmd(
    output_dir: Path,
    seeds: Path,
    cache_dir: Path,
    cache_ttl: int,
    no_cache: bool,
    enrich_descriptions: bool,
    verbose: bool,
    stats: bool,
) -> None:
    """Build catalogs for all six types in one shared-fetch run."""
    setup_logging(verbose=verbose)
    results = asyncio.run(
        build_types(
            types=BUILDABLE_TYPES,
            seeds_path=seeds,
            output_dir=output_dir,
            cache_dir=cache_dir,
            ttl_hours=cache_ttl,
            no_cache=no_cache,
            enrich_descriptions=enrich_descriptions,
        )
    )
    if stats:
        for t in BUILDABLE_TYPES:
            _print_stats(t, results.get(t, []))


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
    _print_stats(selected, items)


if __name__ == "__main__":
    main()
