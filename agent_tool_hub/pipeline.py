"""End-to-end pipeline orchestrator."""

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.discovery import (
    discover_extra_repos,
    discover_from_awesome,
    discover_repos,
    load_extra_repos,
    repo_to_item,
    scan_container_repos,
)
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.models import CatalogOutput, ToolItem
from agent_tool_hub.scorer import score_items
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)

DEFAULT_OUTPUT = Path("agent-tools.json")


async def _enrich_items(
    gh: GitHubClient,
    items: list[ToolItem],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group items by repo
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Sub-phase A: Fetch contributor counts with incremental checkpointing
    repo_names = list(repo_items.keys())

    partial_contributors: dict[str, int] = {}
    if checkpoint:
        partial_contributors = checkpoint.load_partial("06a_contributor_counts")

    names_to_fetch = [n for n in repo_names if n not in partial_contributors]
    logger.info(
        f"Fetching {len(names_to_fetch)} contributor counts "
        f"({len(partial_contributors)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [
            gh.fetch_contributors_count(full_name, client=client)
            for full_name in batch_keys
        ]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch contributors for {key}: {result}")
                partial_contributors[key] = 0
            else:
                partial_contributors[key] = result
        if checkpoint:
            checkpoint.save_partial("06a_contributor_counts", partial_contributors)

    if checkpoint:
        checkpoint.save("06a_contributor_counts", partial_contributors)

    for full_name, count in partial_contributors.items():
        logger.debug(f"Repo '{full_name}' has {count} contributors")
        for item in repo_items.get(full_name, []):
            item.contributors_count = count

    # Sub-phase B: Fetch author profiles with incremental checkpointing
    unique_owners = list(dict.fromkeys(
        item.repo_full_name.split("/")[0] for item in items
    ))

    partial_authors: dict[str, int] = {}
    if checkpoint:
        partial_authors = checkpoint.load_partial("06b_author_profiles")

    owners_to_fetch = [o for o in unique_owners if o not in partial_authors]
    logger.info(
        f"Fetching {len(owners_to_fetch)} author profiles "
        f"({len(partial_authors)} already cached)"
    )

    for batch_start in range(0, len(owners_to_fetch), BATCH_SIZE):
        batch_keys = owners_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_user(owner, client=client) for owner in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch user {key}: {result}")
                partial_authors[key] = 0
            else:
                followers = result["followers"] if result else 0
                partial_authors[key] = followers
        if checkpoint:
            checkpoint.save_partial("06b_author_profiles", partial_authors)

    if checkpoint:
        checkpoint.save("06b_author_profiles", partial_authors)

    for owner, followers in partial_authors.items():
        logger.debug(f"Author '{owner}' has {followers} followers")

    for item in items:
        owner = item.repo_full_name.split("/")[0]
        item.author_followers = partial_authors.get(owner, 0)

    return items


async def run_pipeline(
    output_path: Path = DEFAULT_OUTPUT,
    extra_repos_path: str = "extra-repos.txt",
    no_cache: bool = False,
    cache_ttl: int = 24,
    verbose: bool = False,
) -> list[ToolItem]:
    """Execute the full discovery-to-catalog pipeline."""
    token = resolve_token()
    gh = GitHubClient(token=token)

    checkpoint = PipelineCheckpoint(cache_dir=Path(".cache"), ttl_hours=cache_ttl)
    if no_cache:
        checkpoint.clear()
    checkpoint.cleanup_stale_tmp_files()

    async with httpx.AsyncClient() as client:
        # 1. Search GitHub
        if checkpoint.is_fresh("01_search_repos"):
            repos = checkpoint.load("01_search_repos")
        else:
            repos = await discover_repos(gh, client=client, verbose=verbose)
            checkpoint.save("01_search_repos", repos)

        # 2. Parse awesome repos for additional candidates
        if checkpoint.is_fresh("02_awesome_repos"):
            awesome_repos = checkpoint.load("02_awesome_repos")
        else:
            awesome_repos = await discover_from_awesome(
                gh, repos, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("02_awesome_repos", awesome_repos)
        repos_with_awesome = repos + awesome_repos

        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos_with_awesome}
        if checkpoint.is_fresh("03_all_repos"):
            extra = checkpoint.load("03_all_repos")
        else:
            extra = await discover_extra_repos(
                gh, extra_names, known, client=client, verbose=verbose,
                checkpoint=checkpoint,
            )
            checkpoint.save("03_all_repos", extra)
        all_repos = repos_with_awesome + extra

        # 4. Convert standalone repos to items + scan container repos
        standalone_items = [repo_to_item(r) for r in all_repos]

        if checkpoint.is_fresh("04_tree_items"):
            tree_items_dicts = checkpoint.load("04_tree_items")
            tree_items = [ToolItem(**d) for d in tree_items_dicts]
        else:
            tree_items = await scan_container_repos(
                gh, all_repos, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("04_tree_items", [t.model_dump() for t in tree_items])

        # 5. Combine and deduplicate
        all_items = standalone_items + tree_items
        logger.info(f"Total items before dedup: {len(all_items)}")

        all_items = deduplicate(all_items)
        logger.info(f"Items after dedup: {len(all_items)}")
        # Write-only checkpoint: dedup is cheap and deterministic (no API calls),
        # so we always re-run it. Saved as an audit artifact for crash recovery.
        checkpoint.save("05_deduped_items", [i.model_dump() for i in all_items])

        # 6. Enrich
        if checkpoint.is_fresh("06_enriched_items"):
            enriched_dicts = checkpoint.load("06_enriched_items")
            all_items = [ToolItem(**d) for d in enriched_dicts]
        else:
            all_items = await _enrich_items(
                gh, all_items, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("06_enriched_items", [i.model_dump() for i in all_items])

        # 7. Score
        all_items = score_items(all_items)

        # 8. Sort by quality score
        all_items.sort(key=lambda item: item.quality_score, reverse=True)

        # 9. Write catalog
        _write_catalog(all_items, output_path)

    return all_items


def _write_catalog(items: list[ToolItem], output_path: Path) -> None:
    """Write items to JSON catalog file."""
    item_types = sorted({i.item_type.value for i in items})
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).strftime("%Y-%m-%d"),
        total=len(items),
        item_types=item_types,
        items=items,
    )
    try:
        output_path.write_text(
            json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False) + "\n"
        )
    except OSError as exc:
        logger.error(f"Failed to write catalog to {output_path}: {exc}")
        raise
    logger.info(f"Wrote {len(items)} items to {output_path}")


def print_stats(items: list[ToolItem]) -> None:
    """Print distribution statistics."""
    type_counts = Counter(i.item_type.value for i in items)

    tier_counts: Counter[str] = Counter()
    for item in items:
        if item.quality_score >= 90:
            tier_counts["Excellent (90-100)"] += 1
        elif item.quality_score >= 75:
            tier_counts["Good (75-89)"] += 1
        elif item.quality_score >= 60:
            tier_counts["Fair (60-74)"] += 1
        elif item.quality_score >= 40:
            tier_counts["Risky (40-59)"] += 1
        else:
            tier_counts["Poor (<40)"] += 1

    print(f"\n{'=' * 50}")
    print(f"Agent Tool Hub — {len(items)} items")
    print(f"{'=' * 50}")

    print("\nBy item type:")
    for t, count in type_counts.most_common():
        print(f"  {t:15} {count:5}")

    print("\nBy quality tier:")
    ordered_tiers = [
        "Excellent (90-100)",
        "Good (75-89)",
        "Fair (60-74)",
        "Risky (40-59)",
        "Poor (<40)",
    ]
    for tier in ordered_tiers:
        print(f"  {tier:20} {tier_counts.get(tier, 0):5}")

    print()
