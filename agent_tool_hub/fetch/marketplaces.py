"""Fetch marketplace.json bodies for repos that contain one."""

import asyncio

import httpx
from tqdm import tqdm

from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.identify.plugin import find_marketplace_paths
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def fetch_marketplace_files(
    shared: SharedCache,
    gh: GitHubClient,
    client: httpx.AsyncClient,
) -> dict[str, dict[str, str]]:
    """For each repo that contains a ``marketplace.json``, fetch its raw body.

    Returns ``{repo_full_name: {marketplace_path: raw_text}}``.
    """
    jobs: list[tuple[str, str]] = []
    for full_name, tree in shared.trees.items():
        for mkt_path in find_marketplace_paths(tree=tree, subpath=None):
            jobs.append((full_name, mkt_path))

    if not jobs:
        return {}

    logger.info(f"plugin: fetching {len(jobs)} marketplace.json files")

    async def _one(full_name: str, mkt_path: str) -> tuple[str, str, str | None]:
        repo = shared.repos.get(full_name)
        ref = repo.default_branch if repo else "main"
        content: str | None = None
        slug_is_cloned = (
            shared.local_store is not None and full_name in shared.local_store
        )
        if shared.local_store is not None:
            content = shared.local_store.read_file(slug=full_name, path=mkt_path)
        if content is None and not slug_is_cloned:
            content = await gh.fetch_raw_file(
                full_name=full_name, path=mkt_path, ref=ref, client=client
            )
        return full_name, mkt_path, content

    marketplace_files: dict[str, dict[str, str]] = {}
    tasks = [_one(f, p) for f, p in jobs]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="marketplace.json"):
        full_name, mkt_path, content = await coro
        if content is None:
            continue
        marketplace_files.setdefault(full_name, {})[mkt_path] = content
    return marketplace_files
