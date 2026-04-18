"""Top-level pipeline orchestration.

Two functions:
* ``build_catalogs`` runs shared fetch + identify once across all types,
  then fans out to per-type postprocessing.
* ``_build_catalog_for_type`` runs filter → dedup → enrich × 3 →
  validate → score → write for one type, keyed on its own checkpoint.
"""

import httpx

from agent_tool_hub.catalog_writer import write_catalog
from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import (
    DEFAULT_CLONE_SUBDIR,
    DEFAULT_SHARED_CACHE_SUBDIR,
    PipelineConfig,
)
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.enrich import (
    enrich_github_counts,
    enrich_item_descriptions,
    enrich_readme_descriptions,
)
from agent_tool_hub.fetch import (
    SharedCache,
    clone_repos_parallel,
    fetch_marketplace_files,
    fetch_shared_content,
)
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identify import identify_all_items, validate_seed_coverage
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.score import score_items
from agent_tool_hub.seeds import load_seeds
from agent_tool_hub.utils.logging import get_logger
from agent_tool_hub.validate import validate_items

logger = get_logger(__name__)


async def build_catalogs(
    types: list[AgentExtensionType],
    config: PipelineConfig | None = None,
    gh: GitHubClient | None = None,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Top-level controller. Runs shared fetch + identify once across all
    types, then fans out to per-type postprocessing.
    """
    if config is None:
        config = PipelineConfig()
    if gh is None:
        gh = GitHubClient(token=resolve_token())

    seeds = load_seeds(path=config.seeds_path)

    async with httpx.AsyncClient() as client:
        shared = await fetch_shared_content(
            gh=gh, client=client, config=config, seeds=seeds, types=types
        )
        marketplace_cache: dict[str, dict[str, str]] = (
            await fetch_marketplace_files(shared=shared, gh=gh, client=client)
            if AgentExtensionType.PLUGIN in types
            else {}
        )
        all_items = identify_all_items(
            shared=shared, seeds=seeds, types=types, marketplace_cache=marketplace_cache
        )
        validate_seed_coverage(seeds=seeds, items=all_items, types=types)

        if config.use_clones:
            slugs_with_items = sorted({i.repo_full_name for i in all_items})
            shared.local_store = await clone_repos_parallel(
                slugs=slugs_with_items,
                repos=shared.repos,
                base_dir=config.cache_dir / DEFAULT_SHARED_CACHE_SUBDIR / DEFAULT_CLONE_SUBDIR,
                max_parallel=config.clone_parallel,
                ttl_hours=config.ttl_hours,
            )

        catalogs: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        for item_type in types:
            items_of_type = [i for i in all_items if i.item_type == item_type]
            catalogs[item_type] = await _build_catalog_for_type(
                item_type=item_type,
                items=items_of_type,
                shared=shared,
                gh=gh,
                client=client,
                config=config,
            )
    return catalogs


async def _build_catalog_for_type(
    item_type: AgentExtensionType,
    items: list[AgentExtensionItem],
    shared: SharedCache,
    gh: GitHubClient,
    client: httpx.AsyncClient,
    config: PipelineConfig,
) -> list[AgentExtensionItem]:
    """Per-type pipeline: filter → dedup → enrich × 3 → validate → score → write."""
    checkpoint = PipelineCheckpoint(
        cache_dir=config.cache_dir / item_type.value, ttl_hours=config.ttl_hours
    )
    checkpoint.cleanup_stale_tmp_files()

    checkpoint.save(phase="01_identified", data=[i.model_dump() for i in items])
    logger.info(f"[{item_type.value}] identified {len(items)} raw items")

    items = filter_items(items)
    items = deduplicate(items)

    if config.enrich_descriptions:
        items = await enrich_item_descriptions(
            items=items,
            repos=shared.repos,
            gh=gh,
            client=client,
            checkpoint=checkpoint,
            local_store=shared.local_store,
        )
    items = await enrich_github_counts(items=items, gh=gh, client=client, checkpoint=checkpoint)
    items = await enrich_readme_descriptions(
        items=items,
        repos=shared.repos,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        local_store=shared.local_store,
    )
    items = validate_items(items=items)
    items = score_items(items)
    items.sort(key=lambda i: i.quality_score, reverse=True)
    checkpoint.save(phase="05_scored", data=[i.model_dump() for i in items])

    write_catalog(item_type=item_type, items=items, output_dir=config.output_dir)
    return items
