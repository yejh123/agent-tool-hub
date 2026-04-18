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
    # Source 1 of 3: checkpoint cache.
    results: dict[str, list[dict]] = (
        {} if no_cache else checkpoint.load_partial(_TREES_PHASE).copy()
    )
    from_cache = sum(1 for s in slugs if s in results)

    # Source 2 of 3: local clone store (if provided).
    from_local = 0
    api_todo: list[str] = []
    for slug in slugs:
        if slug in results:
            continue
        if local_store is not None:
            tree = local_store.scan_tree(slug=slug)
            if tree is not None:
                results[slug] = tree
                from_local += 1
                continue
        api_todo.append(slug)

    # Source 3 of 3: GitHub API.
    logger.info(
        f"Trees: {from_cache} cached, {from_local} from local clones, "
        f"{len(api_todo)} to fetch via API"
    )

    if api_todo:
        async def _one(slug: str) -> tuple[str, list[dict]]:
            tree = await gh.fetch_tree(full_name=slug, client=client)
            return slug, tree or []

        tasks = [_one(slug) for slug in api_todo]
        for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="git trees"):
            slug, tree = await coro
            results[slug] = tree
            checkpoint.save_partial(phase=_TREES_PHASE, partial_data=results)

    checkpoint.save(phase=_TREES_PHASE, data=results)
    return {slug: results.get(slug, []) for slug in slugs}
