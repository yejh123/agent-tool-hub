"""Contributor and owner-follower counts — keyed per repo and per owner."""

import asyncio

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def enrich_github_counts(
    items: list[AgentExtensionItem],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Add contributor counts and owner follower counts.

    Dedupes by repo / owner so only one API call per distinct value.
    Uses partial checkpoints so interrupted runs can resume.
    """
    repos = sorted({item.repo_full_name for item in items})
    owners = sorted({item.author for item in items})

    contrib_cache = checkpoint.load_partial("contributors")
    follower_cache = checkpoint.load_partial("followers")

    pending_contrib = [r for r in repos if r not in contrib_cache]
    pending_follow = [o for o in owners if o not in follower_cache]

    async def _contrib(slug: str) -> tuple[str, int]:
        count = await gh.fetch_contributors_count(full_name=slug, client=client)
        return slug, count

    async def _follow(login: str) -> tuple[str, int]:
        user = await gh.fetch_user(username=login, client=client)
        return login, (user or {}).get("followers", 0)

    if pending_contrib:
        logger.info(f"enrich: fetching contributors for {len(pending_contrib)} repos")
        for batch_start in range(0, len(pending_contrib), BATCH_SIZE):
            batch = pending_contrib[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_contrib(s) for s in batch]):
                slug, count = await coro
                contrib_cache[slug] = count
            checkpoint.save_partial(phase="contributors", partial_data=contrib_cache)
    if pending_follow:
        logger.info(f"enrich: fetching followers for {len(pending_follow)} users")
        for batch_start in range(0, len(pending_follow), BATCH_SIZE):
            batch = pending_follow[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_follow(o) for o in batch]):
                login, followers = await coro
                follower_cache[login] = followers
            checkpoint.save_partial(phase="followers", partial_data=follower_cache)

    checkpoint.save(phase="contributors", data=contrib_cache)
    checkpoint.save(phase="followers", data=follower_cache)

    for item in items:
        item.contributors_count = int(contrib_cache.get(item.repo_full_name, 0) or 0)
        item.author_followers = int(follower_cache.get(item.author, 0) or 0)
    return items
