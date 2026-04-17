"""Batch-fetch recursive git trees for repos."""

import asyncio

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

_TREES_PHASE = "repo_trees"


async def fetch_repo_trees(
    slugs: list[str],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    no_cache: bool = False,
) -> dict[str, list[dict]]:
    """Fetch recursive git trees for every slug.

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

    logger.info(f"Fetching git trees for {len(pending)} repos")

    async def _one(slug: str) -> tuple[str, list[dict]]:
        tree = await gh.fetch_tree(full_name=slug, client=client)
        return slug, tree or []

    results = cached.copy()
    tasks = [_one(slug) for slug in pending]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="git trees"):
        slug, tree = await coro
        results[slug] = tree
        checkpoint.save_partial(phase=_TREES_PHASE, partial_data=results)

    checkpoint.save(phase=_TREES_PHASE, data=results)
    return {slug: results.get(slug, []) for slug in slugs}
