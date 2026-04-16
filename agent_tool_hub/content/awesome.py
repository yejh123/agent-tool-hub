"""Awesome-list README fetching and GitHub link extraction."""

import asyncio
import re
from typing import TypedDict

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import NON_OWNER_SEGMENTS, NON_REPO_SEGMENTS
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)

# Matches https://github.com/<owner>/<repo>[/tree/<branch>/<path...>]
# Trailing punctuation (., ), ,, ;) is stripped after capture because
# markdown often embeds URLs in parenthesised links.
GITHUB_LINK_RE = re.compile(
    r"https://github\.com/"
    r"(?P<owner>[A-Za-z0-9_.-]+)/"
    r"(?P<repo>[A-Za-z0-9_.-]+)"
    r"(?:/tree/(?P<branch>[^/\s)]+)(?P<subpath>(?:/[^/\s)]+)*))?"
)

_READMES_PHASE = "awesome_readmes"
_LINKS_PHASE = "awesome_links"


class AwesomeLink(TypedDict):
    """A GitHub link extracted from an awesome README."""

    full_name: str
    subpath: str | None


async def fetch_awesome_readmes(
    *,
    slugs: list[str],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    no_cache: bool = False,
) -> dict[str, str | None]:
    """Fetch README content for every awesome-repo slug.

    Uses incremental partial checkpointing: each successfully fetched
    README is persisted before moving to the next.

    Args:
        slugs: List of ``owner/repo`` slugs to fetch READMEs from.
        gh: GitHub API client.
        client: Shared httpx client.
        checkpoint: Shared-layer checkpoint for persistence.
        no_cache: Re-fetch all READMEs even if already cached.

    Returns:
        Mapping ``{slug: readme_text | None}``. None means fetch failed.
    """
    if no_cache:
        cached: dict[str, str | None] = {}
    else:
        cached = checkpoint.load_partial(_READMES_PHASE)

    pending = [slug for slug in slugs if slug not in cached]
    if not pending:
        logger.info(f"Awesome READMEs: all {len(slugs)} already cached")
        return {slug: cached.get(slug) for slug in slugs}

    logger.info(f"Fetching {len(pending)} awesome READMEs ({len(cached)} cached)")

    async def _one(slug: str) -> tuple[str, str | None]:
        text = await gh.fetch_readme(full_name=slug, client=client)
        return slug, text

    results = cached.copy()
    tasks = [_one(slug) for slug in pending]
    for coro in tqdm(
        asyncio.as_completed(tasks), total=len(tasks), desc="awesome READMEs"
    ):
        slug, text = await coro
        results[slug] = text
        checkpoint.save_partial(phase=_READMES_PHASE, partial_data=results)

    checkpoint.save(phase=_READMES_PHASE, data=results)
    return {slug: results.get(slug) for slug in slugs}


def extract_github_links(readme_text: str) -> list[AwesomeLink]:
    """Parse a README and return deduplicated GitHub links.

    Preserves ``/tree/branch/path`` subpaths as ``subpath`` on the link
    record, so downstream identifiers can restrict their search to the
    linked subdirectory.

    Pure function — no I/O. Safe to run on arbitrary text.
    """
    seen: set[tuple[str, str | None]] = set()
    results: list[AwesomeLink] = []
    for match in GITHUB_LINK_RE.finditer(readme_text):
        owner = match.group("owner")
        repo = match.group("repo").rstrip(".")
        if owner in NON_OWNER_SEGMENTS or repo in NON_REPO_SEGMENTS:
            continue
        subpath_raw = match.group("subpath")
        subpath: str | None
        if subpath_raw:
            subpath = subpath_raw.lstrip("/").rstrip(").,;")
            if not subpath:
                subpath = None
        else:
            subpath = None
        full_name = f"{owner}/{repo}"
        key = (full_name, subpath)
        if key in seen:
            continue
        seen.add(key)
        results.append({"full_name": full_name, "subpath": subpath})
    return results


def extract_links_from_readmes(
    readmes: dict[str, str | None],
) -> dict[str, list[AwesomeLink]]:
    """Run :func:`extract_github_links` across a whole readme mapping.

    Returns ``{awesome_slug: [AwesomeLink, ...]}``. Slugs with empty or
    missing READMEs are mapped to an empty list.
    """
    links_by_source: dict[str, list[AwesomeLink]] = {}
    for slug, readme in readmes.items():
        if not readme:
            links_by_source[slug] = []
            continue
        links_by_source[slug] = extract_github_links(readme)
    return links_by_source


def save_links(
    *, links_by_source: dict[str, list[AwesomeLink]], checkpoint: PipelineCheckpoint
) -> None:
    """Persist the links-by-source mapping to the shared checkpoint."""
    # TypedDict serialises cleanly as dict — no custom encoder needed.
    checkpoint.save(phase=_LINKS_PHASE, data=links_by_source)
