"""README-level enrichment: extract the first meaningful paragraph."""

import asyncio
import re
from typing import TYPE_CHECKING

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem, RepoMetadata
from agent_tool_hub.utils.logging import get_logger

if TYPE_CHECKING:
    from agent_tool_hub.fetch.clones import LocalRepoStore

logger = get_logger(__name__)

_README_FILENAMES = ("README.md", "readme.md", "Readme.md")
_READ_ME_PHASE = "readme_desc"

_TITLE_RE = re.compile(r"^#{1,6}\s")
_BADGE_RE = re.compile(r"^\[!\[")
_HTML_TAG_RE = re.compile(r"^<")
_SETEXT_UNDERLINE_RE = re.compile(r"^(={3,}|-{3,})\s*$")


def extract_readme_description(readme_text: str) -> str | None:
    """Extract the first meaningful paragraph from a README.

    Skips ATX headings (``# ...``), setext headings (underlined with
    ``===`` or ``---``), badges, blank lines, HTML tags, and GitHub
    alerts.  Returns the first remaining non-empty line, stripped,
    or ``None`` if nothing qualifies.
    """
    lines = readme_text.splitlines()
    skip_indices: set[int] = set()

    for i, line in enumerate(lines):
        if _SETEXT_UNDERLINE_RE.match(line.strip()) and i > 0:
            prev = lines[i - 1].strip()
            if prev and not _SETEXT_UNDERLINE_RE.match(prev):
                skip_indices.add(i - 1)
                skip_indices.add(i)

    for i, line in enumerate(lines):
        if i in skip_indices:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if _TITLE_RE.match(stripped):
            continue
        if _BADGE_RE.match(stripped):
            continue
        if _HTML_TAG_RE.match(stripped):
            continue
        if stripped.startswith("[!"):
            continue
        return stripped
    return None


async def enrich_readme_descriptions(
    items: list[AgentExtensionItem],
    repos: dict[str, RepoMetadata],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    local_store: "LocalRepoStore | None" = None,
) -> list[AgentExtensionItem]:
    """Fetch the README under each item's source path and extract the first line.

    For items with ``path_in_repo``, fetches ``{path_in_repo}/README.md``.
    For repo-level items (no path), fetches the repo root README.
    Dedupes by ``(repo_full_name, path_in_repo)`` so each README is
    fetched at most once.  Uses partial checkpoints for resumption.

    If ``local_store`` is provided, file reads check it first; a miss
    falls through to the GitHub API.
    """
    readme_cache: dict[str, str | None] = checkpoint.load_partial(_READ_ME_PHASE)

    seen_keys: dict[str, tuple[str, str | None]] = {}
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        if cache_key not in seen_keys:
            seen_keys[cache_key] = (item.repo_full_name, item.path_in_repo)

    pending = [
        (key, slug, path) for key, (slug, path) in seen_keys.items() if key not in readme_cache
    ]

    if pending:
        logger.info(f"enrich: fetching {len(pending)} path-level READMEs")

        async def _fetch_one(cache_key: str, slug: str, path: str | None) -> tuple[str, str | None]:
            repo = repos.get(slug)
            ref = repo.default_branch if repo else "main"
            # A registered clone is an authoritative snapshot of the
            # repo's filesystem: if the file isn't there, don't ask the
            # API. (If the slug isn't registered, fall back to API.)
            slug_is_cloned = local_store is not None and slug in local_store
            if path:
                for fname in _README_FILENAMES:
                    full_path = f"{path}/{fname}"
                    text: str | None = None
                    if local_store is not None:
                        text = local_store.read_file(slug=slug, path=full_path)
                    if text is None and not slug_is_cloned:
                        text = await gh.fetch_raw_file(
                            full_name=slug, path=full_path, ref=ref, client=client
                        )
                    if text is not None:
                        return cache_key, extract_readme_description(readme_text=text)
                return cache_key, None
            # Repo-level: try local first (root README), then API.
            text = None
            if local_store is not None:
                for fname in _README_FILENAMES:
                    text = local_store.read_file(slug=slug, path=fname)
                    if text is not None:
                        break
            if text is None and not slug_is_cloned:
                text = await gh.fetch_readme(full_name=slug, client=client)
            if text is None:
                return cache_key, None
            return cache_key, extract_readme_description(readme_text=text)

        for batch_start in range(0, len(pending), BATCH_SIZE):
            batch = pending[batch_start : batch_start + BATCH_SIZE]
            coros = [_fetch_one(k, s, p) for k, s, p in batch]
            for coro in asyncio.as_completed(coros):
                cache_key, desc = await coro
                readme_cache[cache_key] = desc
            checkpoint.save_partial(phase=_READ_ME_PHASE, partial_data=readme_cache)

    updated = 0
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        desc = readme_cache.get(cache_key)
        if desc:
            item.readme_description = desc
            updated += 1
    logger.info(f"enrich: readme_description set on {updated}/{len(items)} items")
    return items
