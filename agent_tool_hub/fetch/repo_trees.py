"""Batch-fetch recursive git trees for repos."""

import asyncio
from typing import TYPE_CHECKING

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.utils.logging import get_logger

if TYPE_CHECKING:
    from agent_tool_hub.fetch.clones import LocalRepoStore

logger = get_logger(__name__)

_TREES_PHASE = "repo_trees"


async def fetch_repo_trees(
    slugs: list[str],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    no_cache: bool = False,
    local_store: "LocalRepoStore | None" = None,
) -> dict[str, list[dict]]:
    """Fetch recursive git trees for every slug.

    Precedence per slug:
    1. ``checkpoint`` cache (unless ``no_cache``).
    2. ``local_store`` (if given and slug has been registered) — walks
       the clone directory to produce the same tree shape as the API,
       which avoids the GitHub API call entirely.
    3. ``gh.fetch_tree`` — API fallback.

    Failures (404, auth errors, etc.) map to an empty list rather than
    being raised, and are left out of ``dead_links`` here — callers
    should drop slugs for which the metadata fetch already failed.
    """
    if no_cache:
        cached: dict[str, list[dict]] = {}
    else:
        cached = checkpoint.load_partial(_TREES_PHASE)

    pending = [slug for slug in slugs if slug not in cached]
    if not pending:
        logger.info(f"Trees: all {len(slugs)} already cached")
        return {slug: cached.get(slug, []) for slug in slugs}

    # First pass: resolve locally where possible.
    results = cached.copy()
    api_pending: list[str] = []
    local_hits = 0
    if local_store is not None:
        for slug in pending:
            tree = local_store.scan_tree(slug=slug)
            if tree is not None:
                results[slug] = tree
                local_hits += 1
            else:
                api_pending.append(slug)
        if local_hits:
            logger.info(f"Trees: {local_hits} resolved from local clones")
    else:
        api_pending = pending

    if not api_pending:
        checkpoint.save(phase=_TREES_PHASE, data=results)
        return {slug: results.get(slug, []) for slug in slugs}

    logger.info(f"Fetching git trees for {len(api_pending)} repos via API")

    async def _one(slug: str) -> tuple[str, list[dict]]:
        tree = await gh.fetch_tree(full_name=slug, client=client)
        return slug, tree or []

    tasks = [_one(slug) for slug in api_pending]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="git trees"):
        slug, tree = await coro
        results[slug] = tree
        checkpoint.save_partial(phase=_TREES_PHASE, partial_data=results)

    checkpoint.save(phase=_TREES_PHASE, data=results)
    return {slug: results.get(slug, []) for slug in slugs}
