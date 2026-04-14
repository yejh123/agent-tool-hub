"""End-to-end pipeline orchestrator."""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.discovery import (
    _repo_to_item,
    discover_extra_repos,
    discover_from_awesome,
    discover_repos,
    load_extra_repos,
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
    *,
    client: httpx.AsyncClient,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group by repo to avoid duplicate API calls
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Fetch contributors per repo
    for full_name, repo_group in repo_items.items():
        count = await gh.fetch_contributors_count(full_name, client=client)
        for item in repo_group:
            item.contributors_count = count

    # Fetch author followers (dedup by owner)
    seen_owners: dict[str, int] = {}
    for item in items:
        owner = item.repo_full_name.split("/")[0]
        if owner not in seen_owners:
            user = await gh.fetch_user(owner, client=client)
            seen_owners[owner] = user["followers"] if user else 0
        item.author_followers = seen_owners[owner]

    return items


async def run_pipeline(
    output_path: Path = DEFAULT_OUTPUT,
    extra_repos_path: str = "extra-repos.txt",
) -> list[ToolItem]:
    """Execute the full discovery-to-catalog pipeline."""
    token = resolve_token()
    gh = GitHubClient(token=token)

    async with httpx.AsyncClient() as client:
        # 1. Search GitHub
        repos = await discover_repos(gh, client=client)

        # 2. Parse awesome repos for additional candidates
        awesome_repos = await discover_from_awesome(gh, repos, client=client)
        repos.extend(awesome_repos)

        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos}
        extra = await discover_extra_repos(gh, extra_names, known, client=client)
        repos.extend(extra)

        # 4. Convert standalone repos to items
        standalone_items = [_repo_to_item(r) for r in repos]

        # 5. Scan container repos for in-repo items
        tree_items = await scan_container_repos(gh, repos, client=client)

        # 6. Combine
        all_items = standalone_items + tree_items
        logger.info(f"Total items before dedup: {len(all_items)}")

        # 7. Deduplicate
        all_items = deduplicate(all_items)
        logger.info(f"Items after dedup: {len(all_items)}")

        # 8. Enrich
        all_items = await _enrich_items(gh, all_items, client=client)

        # 9. Score
        all_items = score_items(all_items)

        # 10. Sort by quality score
        all_items.sort(key=lambda item: item.quality_score, reverse=True)

        # 11. Write catalog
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

    print(f"\n{'='*50}")
    print(f"Agent Tool Hub — {len(items)} items")
    print(f"{'='*50}")

    print("\nBy item type:")
    for t, count in type_counts.most_common():
        print(f"  {t:15} {count:5}")

    print("\nBy quality tier:")
    ordered_tiers = [
        "Excellent (90-100)", "Good (75-89)", "Fair (60-74)", "Risky (40-59)", "Poor (<40)"
    ]
    for tier in ordered_tiers:
        print(f"  {tier:20} {tier_counts.get(tier, 0):5}")

    print()
