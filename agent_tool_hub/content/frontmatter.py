"""Optional per-item metadata enrichment.

Many agent extensions keep their canonical ``name`` and ``description``
in a structured header at the top of their primary file:

* ``skill`` → YAML frontmatter of ``<path>/SKILL.md``
* ``subagent`` / ``command`` → YAML frontmatter of the ``<path>.md`` itself
* ``plugin`` → JSON body of ``<path>/.claude-plugin/plugin.json``

The repo-level description the identifiers fall back to is uniform
per repo — per-item descriptions are a major quality upgrade.

PyYAML handles block scalars (``>``, ``|``) and multiline descriptions
correctly; stdlib ``json`` handles ``plugin.json``.
"""

import asyncio
import json
import re
from pathlib import Path

import httpx
import yaml
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)

_FRONTMATTER_PHASE = "frontmatter"
_FM_RE = re.compile(r"^---\s*\n(.*?)^---\s*$", re.DOTALL | re.MULTILINE)


def _primary_metadata_path(item: AgentExtensionItem) -> str | None:
    """Return the repo-relative path whose metadata defines this item.

    Returns None for items whose primary file cannot be located (repo-level
    items with ``path_in_repo is None`` for types other than plugin root).
    """
    if item.item_type == AgentExtensionType.SKILL:
        if not item.path_in_repo:
            return None
        return f"{item.path_in_repo}/SKILL.md"
    if item.item_type in {AgentExtensionType.SUBAGENT, AgentExtensionType.COMMAND}:
        if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
            return None
        return item.path_in_repo
    if item.item_type == AgentExtensionType.PLUGIN:
        if item.path_in_repo is None:
            # Path-C fallback plugin lives at repo root
            return ".claude-plugin/plugin.json"
        return f"{item.path_in_repo}/.claude-plugin/plugin.json"
    return None


def _parse_frontmatter(text: str) -> dict | None:
    """Return parsed YAML frontmatter dict or None if absent / invalid."""
    m = _FM_RE.search(text)
    if not m:
        return None
    try:
        data = yaml.safe_load(m.group(1))
    except yaml.YAMLError as exc:
        logger.debug(f"frontmatter YAML parse failed: {exc}")
        return None
    return data if isinstance(data, dict) else None


def _parse_metadata(text: str, path: str) -> dict | None:
    """Parse YAML frontmatter or JSON body depending on the file path."""
    if path.endswith(".json"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            logger.debug(f"JSON parse failed for {path}: {exc}")
            return None
        return data if isinstance(data, dict) else None
    return _parse_frontmatter(text=text)


def _extract_name_desc(fm: dict) -> tuple[str | None, str | None]:
    """Pull ``name`` / ``description`` strings from a parsed frontmatter."""
    name = fm.get("name")
    desc = fm.get("description")
    name = name.strip() if isinstance(name, str) else None
    if isinstance(desc, str):
        desc = desc.strip()
    else:
        desc = None
    return name, desc


async def enrich_item_descriptions(
    *,
    items: list[AgentExtensionItem],
    repos: dict[str, RepoMetadata],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Fetch per-item markdown frontmatter and overwrite name/description.

    Mutates ``items`` in place and returns them. Uses the shared
    checkpoint partial cache keyed by ``item_id`` so interrupted runs
    resume cheaply and successive builds for different types skip work
    that's already done.

    Items whose primary markdown cannot be found, or whose frontmatter
    is absent/unparseable, retain the identifier-supplied name and
    description. We never overwrite a longer description with a shorter
    fallback.
    """
    cache = checkpoint.load_partial(_FRONTMATTER_PHASE)

    pending = [i for i in items if i.item_id not in cache]
    if not pending:
        logger.info(f"frontmatter: all {len(items)} already cached")
    else:
        logger.info(f"frontmatter: fetching {len(pending)} markdown files")

    async def _one(item: AgentExtensionItem) -> tuple[str, dict | None]:
        path = _primary_metadata_path(item=item)
        if path is None:
            return item.item_id, None
        repo = repos.get(item.repo_full_name)
        ref = repo.default_branch if repo else "main"
        text = await gh.fetch_raw_file(
            full_name=item.repo_full_name, path=path, ref=ref, client=client
        )
        if text is None:
            return item.item_id, None
        return item.item_id, _parse_metadata(text=text, path=path)

    if pending:
        tasks = [_one(i) for i in pending]
        for coro in tqdm(
            asyncio.as_completed(tasks), total=len(tasks), desc="frontmatter"
        ):
            item_id, fm = await coro
            cache[item_id] = fm if isinstance(fm, dict) else {}
        checkpoint.save_partial(phase=_FRONTMATTER_PHASE, partial_data=cache)

    updated = 0
    for item in items:
        fm = cache.get(item.item_id)
        if not isinstance(fm, dict) or not fm:
            continue
        name, desc = _extract_name_desc(fm=fm)
        if name and len(name) < 120:
            item.name = name
        # Always prefer the frontmatter description when present — even a
        # short per-item description beats the repo-level fallback.
        if desc:
            item.description = desc
            updated += 1
    logger.info(f"frontmatter: updated description on {updated}/{len(items)} items")
    return items


def frontmatter_cache_path(cache_dir: Path) -> Path:
    """Return the on-disk path the partial cache uses (for debugging)."""
    return cache_dir / f"{_FRONTMATTER_PHASE}.json"
