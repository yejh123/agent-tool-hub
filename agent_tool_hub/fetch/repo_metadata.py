"""Batch fetch repo metadata with dead-link quarantine."""

import asyncio
import time

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import DEAD_LINK_TTL_DAYS
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import RepoMetadata
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

_METADATA_PHASE = "repo_metadata"
_DEAD_LINKS_PHASE = "dead_links"


def _api_response_to_metadata(parsed: dict, default_branch: str = "main") -> RepoMetadata:
    """Convert ``GitHubClient.parse_repo_response`` output into a RepoMetadata.

    ``parse_repo_response`` returns a flat dict; we re-shape fields to match
    the Pydantic model and preserve the default branch.
    """
    return RepoMetadata(
        full_name=parsed["full_name"],
        name=parsed["name"],
        owner=parsed["owner_login"],
        description=parsed["description"],
        stars=parsed["stars"],
        forks=parsed["forks"],
        license=parsed["license"],
        language=parsed["language"],
        topics=parsed["topics"],
        updated_at=parsed["updated_at"],
        created_at=parsed["created_at"],
        html_url=parsed["html_url"],
        default_branch=parsed.get("default_branch", default_branch),
    )


def _load_dead_links(checkpoint: PipelineCheckpoint) -> dict[str, dict]:
    """Load ``{slug: {timestamp, reason}}`` entries, purging expired ones."""
    raw = checkpoint.load_partial(_DEAD_LINKS_PHASE)
    now = time.time()
    ttl_seconds = DEAD_LINK_TTL_DAYS * 86400
    live: dict[str, dict] = {}
    for slug, info in raw.items():
        if not isinstance(info, dict):
            continue
        ts = info.get("timestamp", 0)
        if now - ts < ttl_seconds:
            live[slug] = info
    return live


async def fetch_repo_metadata(
    slugs: list[str],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    no_cache: bool = False,
) -> dict[str, RepoMetadata]:
    """Fetch metadata for every slug, quarantining dead links.

    Uses partial checkpointing on both successes and failures. A slug in
    ``dead_links.json`` younger than ``DEAD_LINK_TTL_DAYS`` is skipped.

    Args:
        slugs: ``owner/repo`` identifiers to fetch.
        gh: GitHub client.
        client: Shared httpx client.
        checkpoint: Shared-layer checkpoint.
        no_cache: Ignore previously-cached successes and dead-link entries.

    Returns:
        Mapping ``{slug: RepoMetadata}`` — only for successful fetches.
    """
    if no_cache:
        cached: dict[str, dict] = {}
        dead: dict[str, dict] = {}
    else:
        cached = checkpoint.load_partial(_METADATA_PHASE)
        dead = _load_dead_links(checkpoint=checkpoint)

    # Need-fetch list = slugs not yet cached and not quarantined
    pending = [slug for slug in slugs if slug not in cached and slug not in dead]
    if dead:
        skipped_dead = sum(1 for slug in slugs if slug in dead)
        logger.info(f"Repo metadata: skipping {skipped_dead} quarantined dead links")

    if not pending:
        logger.info(f"Repo metadata: all {len(slugs)} already known")
        return {
            slug: RepoMetadata.model_validate(data)
            for slug, data in cached.items()
            if slug in slugs
        }

    logger.info(f"Fetching metadata for {len(pending)} repos")

    async def _one(slug: str) -> tuple[str, dict | None, str | None]:
        raw = await gh.fetch_repo(full_name=slug, client=client)
        if raw is None:
            return slug, None, "fetch_returned_none"
        # Need default_branch from raw response — refetch full JSON via get
        # since parse_repo_response does not preserve it. We already have the
        # parsed dict; branch comes through by extending parse_repo_response
        # output in a follow-up, but for now default to "main".
        return slug, raw, None

    results_raw = cached.copy()
    new_dead = dead.copy()
    tasks = [_one(slug) for slug in pending]
    for coro in tqdm(
        asyncio.as_completed(tasks), total=len(tasks), desc="repo metadata"
    ):
        slug, raw, failure_reason = await coro
        if raw is None:
            new_dead[slug] = {"timestamp": time.time(), "reason": failure_reason or "unknown"}
            checkpoint.save_partial(phase=_DEAD_LINKS_PHASE, partial_data=new_dead)
            continue
        # Store the raw parsed dict so resumption is JSON-friendly
        meta = _api_response_to_metadata(parsed=raw)
        results_raw[slug] = meta.model_dump()
        checkpoint.save_partial(phase=_METADATA_PHASE, partial_data=results_raw)

    checkpoint.save(phase=_METADATA_PHASE, data=results_raw)
    checkpoint.save(phase=_DEAD_LINKS_PHASE, data=new_dead)

    return {
        slug: RepoMetadata.model_validate(results_raw[slug])
        for slug in slugs
        if slug in results_raw
    }
