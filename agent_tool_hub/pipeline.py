"""End-to-end pipeline orchestrator."""

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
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
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group items by repo
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Fetch all contributor counts concurrently
    repo_names = list(repo_items.keys())
    contributor_coros = [
        gh.fetch_contributors_count(full_name, client=client)
        for full_name in repo_names
    ]
    contributor_counts = await asyncio.gather(*contributor_coros, return_exceptions=True)

    for full_name, count in zip(repo_names, contributor_counts, strict=True):
        if isinstance(count, Exception):
            logger.warning(f"Failed to fetch contributors for {full_name}: {count}")
            count = 0
        logger.debug(f"Repo '{full_name}' has {count} contributors")
        for item in repo_items[full_name]:
            item.contributors_count = count

    # Fetch all author profiles concurrently
    unique_owners = list(dict.fromkeys(item.repo_full_name.split("/")[0] for item in items))
    user_coros = [gh.fetch_user(owner, client=client) for owner in unique_owners]
    user_results = await asyncio.gather(*user_coros, return_exceptions=True)

    seen_owners: dict[str, int] = {}
    for owner, user in zip(unique_owners, user_results, strict=True):
        if isinstance(user, Exception):
            logger.warning(f"Failed to fetch user {owner}: {user}")
            followers = 0
        else:
            followers = user["followers"] if user else 0
        seen_owners[owner] = followers
        logger.debug(f"Author '{owner}' has {followers} followers")

    for item in items:
        owner = item.repo_full_name.split("/")[0]
        item.author_followers = seen_owners[owner]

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

    checkpoint = PipelineCheckpoint(
        cache_dir=Path(".cache"),
        ttl_hours=cache_ttl,
    )
    if no_cache:
        checkpoint.clear()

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
            awesome_repos = await discover_from_awesome(gh, repos, client=client, verbose=verbose)
            checkpoint.save("02_awesome_repos", awesome_repos)
        repos_with_awesome = repos + awesome_repos

        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos_with_awesome}
        if checkpoint.is_fresh("03_all_repos"):
            extra = checkpoint.load("03_all_repos")
        else:
            extra = await discover_extra_repos(
                gh, extra_names, known, client=client, verbose=verbose
            )
            checkpoint.save("03_all_repos", extra)
        all_repos = repos_with_awesome + extra

        # 4. Convert standalone repos to items + scan container repos
        standalone_items = [repo_to_item(r) for r in all_repos]

        if checkpoint.is_fresh("04_tree_items"):
            tree_items_dicts = checkpoint.load("04_tree_items")
            tree_items = [ToolItem(**d) for d in tree_items_dicts]
        else:
            tree_items = await scan_container_repos(gh, all_repos, client=client, verbose=verbose)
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
            all_items = await _enrich_items(gh, all_items, client=client, verbose=verbose)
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
