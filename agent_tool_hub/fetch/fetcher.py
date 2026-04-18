"""Top-level shared fetch: awesome → links → metadata → trees."""

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import (
    DEFAULT_CLONE_SUBDIR,
    DEFAULT_SHARED_CACHE_SUBDIR,
    PipelineConfig,
)
from agent_tool_hub.fetch.awesome_readmes import (
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links_checkpoint,
)
from agent_tool_hub.fetch.clones import scan_existing_clones
from agent_tool_hub.fetch.repo_metadata import fetch_repo_metadata
from agent_tool_hub.fetch.repo_trees import fetch_repo_trees
from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionType
from agent_tool_hub.seeds import Seeds, collect_awesome_repo_slugs
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def fetch_shared_content(
    gh: GitHubClient,
    client: httpx.AsyncClient,
    config: PipelineConfig,
    seeds: Seeds,
    types: list[AgentExtensionType],
) -> SharedCache:
    """Run every shared stage and return a populated SharedCache."""
    checkpoint = PipelineCheckpoint(
        cache_dir=config.cache_dir / DEFAULT_SHARED_CACHE_SUBDIR,
        ttl_hours=config.ttl_hours,
    )
    checkpoint.cleanup_stale_tmp_files()

    awesome_slugs = collect_awesome_repo_slugs(seeds=seeds, types=types)
    logger.info(
        f"Shared layer: {len(awesome_slugs)} awesome repos across {len(types)} types"
    )

    readmes = await fetch_awesome_readmes(
        slugs=awesome_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
    )

    links_by_source = extract_links_from_readmes(readmes=readmes)
    save_links_checkpoint(links_by_source=links_by_source, checkpoint=checkpoint)

    unique_links = {link["full_name"] for links in links_by_source.values() for link in links}
    all_target_slugs = sorted(unique_links | set(awesome_slugs))
    logger.info(
        f"Link extraction: {len(unique_links)} unique link targets "
        f"→ {len(all_target_slugs)} repos to fetch"
    )

    repos = await fetch_repo_metadata(
        slugs=all_target_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
    )

    # If --use-clones, reuse any clones still within TTL from a prior run
    # so the tree phase can read them locally instead of hitting the API.
    local_store = None
    if config.use_clones:
        local_store = scan_existing_clones(
            base_dir=config.cache_dir / DEFAULT_SHARED_CACHE_SUBDIR / DEFAULT_CLONE_SUBDIR,
            ttl_hours=config.ttl_hours,
        )

    live_slugs = list(repos.keys())
    trees = await fetch_repo_trees(
        slugs=live_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
        local_store=local_store,
    )

    return SharedCache(
        awesome_slugs=awesome_slugs,
        readmes=readmes,
        links_by_source=links_by_source,
        repos=repos,
        trees=trees,
        local_store=local_store,
    )
