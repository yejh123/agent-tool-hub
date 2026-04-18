"""Frontmatter enrichment: parse YAML/JSON/TOML metadata for each item.

Each agent extension type has a primary metadata file that carries its
canonical ``name`` and ``description``:

* ``skill`` → YAML frontmatter of ``<path>/SKILL.md``
* ``subagent`` / ``command`` → YAML frontmatter of the ``<path>.md`` itself
* ``plugin`` → JSON body of ``<path>/.claude-plugin/plugin.json``
* ``hook`` → JSON body of ``<path>/hooks.json``
* ``mcp_server`` → JSON body of ``<path>/package.json``

The repo-level description the identifiers fall back to is uniform
per repo — per-item descriptions are a major quality upgrade.

PyYAML handles block scalars (``>``, ``|``) and multiline descriptions
correctly; stdlib ``json`` handles JSON metadata files.
"""

import asyncio
import json
import re
import tomllib
from typing import TYPE_CHECKING

import httpx
import yaml
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import MAX_FRONTMATTER_NAME_LENGTH
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata
from agent_tool_hub.utils.logging import get_logger

if TYPE_CHECKING:
    from agent_tool_hub.fetch.clones import LocalRepoStore

logger = get_logger(__name__)

_FRONTMATTER_PHASE = "frontmatter"
_FM_RE = re.compile(r"^---\s*\n(.*?)^---\s*$", re.DOTALL | re.MULTILINE)

# Keys recognised by the lenient fallback parser (YAML-first, then regex).
# Covers frontmatter keys used by Claude Code skills, subagents, and commands.
_KNOWN_KEYS = ("name", "description", "model", "color", "tools", "allowedTools")
_KEY_RE = re.compile(r"^(" + "|".join(_KNOWN_KEYS) + r"):\s*(.*)", re.MULTILINE)


def _metadata_candidates(item: AgentExtensionItem) -> list[str]:
    """Return repo-relative paths to try for this item's metadata, best-first.

    Returns an empty list for items whose metadata file cannot be located.
    Most types have a single candidate; MCP servers try ``package.json``
    first then ``pyproject.toml`` as a fallback for Python-based servers.
    """
    if item.item_type == AgentExtensionType.SKILL:
        if not item.path_in_repo:
            return []
        return [f"{item.path_in_repo}/SKILL.md"]
    if item.item_type in {AgentExtensionType.SUBAGENT, AgentExtensionType.COMMAND}:
        if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
            return []
        return [item.path_in_repo]
    if item.item_type == AgentExtensionType.PLUGIN:
        if item.path_in_repo is None:
            return [".claude-plugin/plugin.json"]
        return [f"{item.path_in_repo}/.claude-plugin/plugin.json"]
    if item.item_type == AgentExtensionType.HOOK:
        if item.path_in_repo:
            return [f"{item.path_in_repo}/hooks.json"]
        return ["hooks/hooks.json"]
    if item.item_type == AgentExtensionType.MCP_SERVER:
        prefix = f"{item.path_in_repo}/" if item.path_in_repo else ""
        return [f"{prefix}package.json", f"{prefix}pyproject.toml"]
    return []


def _parse_frontmatter_lenient(raw_body: str) -> dict | None:
    """Regex-based fallback for frontmatter that breaks ``yaml.safe_load``.

    Multi-line ``description`` values in Claude Code agent files often
    contain XML ``<example>`` blocks with inner ``user: "..."`` lines
    that YAML interprets as mapping keys.  This parser recognises only
    known top-level keys and collects everything until the next key as
    the value.
    """
    lines = raw_body.split("\n")
    result: dict[str, str] = {}
    current_key: str | None = None
    current_lines: list[str] = []

    for line in lines:
        m = _KEY_RE.match(line)
        if m:
            if current_key is not None:
                result[current_key] = "\n".join(current_lines).strip()
            current_key = m.group(1)
            current_lines = [m.group(2)]
        elif current_key is not None:
            current_lines.append(line)

    if current_key is not None:
        result[current_key] = "\n".join(current_lines).strip()

    return result if result else None


def _parse_frontmatter(text: str) -> dict | None:
    """Return parsed YAML frontmatter dict, falling back to lenient regex.

    Tries ``yaml.safe_load`` first.  When that fails (e.g. multi-line
    descriptions with XML blocks), falls back to ``_parse_frontmatter_lenient``.
    """
    m = _FM_RE.search(text)
    if not m:
        return None
    raw_body = m.group(1)
    try:
        data = yaml.safe_load(raw_body)
        if isinstance(data, dict):
            return data
    except yaml.YAMLError:
        pass
    return _parse_frontmatter_lenient(raw_body=raw_body)


def _parse_metadata(text: str, path: str) -> dict | None:
    """Parse YAML frontmatter, JSON body, or TOML depending on the file path."""
    if path.endswith(".json"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            logger.debug(f"JSON parse failed for {path}: {exc}")
            return None
        return data if isinstance(data, dict) else None
    if path.endswith(".toml"):
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            logger.debug(f"TOML parse failed for {path}: {exc}")
            return None
        # pyproject.toml keeps name/description under [project]
        return data.get("project") if isinstance(data, dict) else None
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


_HOOK_EVENT_TYPES = (
    "SessionStart",
    "SessionEnd",
    "UserPromptSubmit",
    "PreToolUse",
    "PostToolUse",
    "PostToolUseFailure",
    "PermissionRequest",
    "PermissionDenied",
    "Notification",
    "SubagentStart",
    "SubagentStop",
    "TaskCreated",
    "TaskCompleted",
    "Stop",
    "StopFailure",
    "TeammateIdle",
    "InstructionsLoaded",
    "ConfigChange",
    "CwdChanged",
    "FileChanged",
    "WorktreeCreate",
    "WorktreeRemove",
    "PreCompact",
    "PostCompact",
    "Elicitation",
    "ElicitationResult",
)


def _extract_hook_desc(parsed: dict) -> tuple[str | None, str | None]:
    """Extract name/description from a hooks.json structure.

    hooks.json has no top-level name/description — its structure is
    ``{"hooks": {"PreToolUse": [...], ...}}``. When no explicit description
    is present, synthesise one from the event types found.
    """
    name, desc = _extract_name_desc(fm=parsed)
    if desc:
        return name, desc
    hooks_obj = parsed.get("hooks", {})
    if not isinstance(hooks_obj, dict):
        return name, None
    events = [k for k in hooks_obj if k in _HOOK_EVENT_TYPES]
    if not events:
        return name, None
    return name, f"Hooks for {', '.join(events)} events"


async def enrich_item_descriptions(
    items: list[AgentExtensionItem],
    repos: dict[str, RepoMetadata],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
    local_store: "LocalRepoStore | None" = None,
) -> list[AgentExtensionItem]:
    """Fetch per-item markdown frontmatter and overwrite name/description.

    Mutates ``items`` in place and returns them. Uses the shared
    checkpoint partial cache keyed by ``item_id`` so interrupted runs
    resume cheaply and successive builds for different types skip work
    that's already done.

    If ``local_store`` is provided, file reads check it first; a miss
    falls through to the GitHub API (``gh.fetch_raw_file``). This lets
    ``build --use-clones`` skip rate-limited API calls for the repos
    that were cloned locally.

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
        candidates = _metadata_candidates(item=item)
        if not candidates:
            return item.item_id, None
        repo = repos.get(item.repo_full_name)
        ref = repo.default_branch if repo else "main"
        # A registered clone is an authoritative snapshot of the repo
        # filesystem: if the metadata file isn't there, it isn't there.
        # Don't second-guess a clone with an API call.
        slug_is_cloned = local_store is not None and item.repo_full_name in local_store
        for path in candidates:
            text: str | None = None
            if local_store is not None:
                text = local_store.read_file(slug=item.repo_full_name, path=path)
            if text is None and not slug_is_cloned:
                text = await gh.fetch_raw_file(
                    full_name=item.repo_full_name, path=path, ref=ref, client=client
                )
            if text is None:
                continue
            parsed = _parse_metadata(text=text, path=path)
            if parsed:
                return item.item_id, parsed
        return item.item_id, None

    if pending:
        tasks = [_one(i) for i in pending]
        for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="frontmatter"):
            item_id, fm = await coro
            cache[item_id] = fm if isinstance(fm, dict) else {}
        checkpoint.save_partial(phase=_FRONTMATTER_PHASE, partial_data=cache)

    updated = 0
    for item in items:
        fm = cache.get(item.item_id)
        if not isinstance(fm, dict) or not fm:
            continue
        # Store all parsed metadata as flat string dict
        item.item_metadata = {k: str(v).strip() for k, v in fm.items() if v is not None}
        if item.item_type == AgentExtensionType.HOOK:
            name, desc = _extract_hook_desc(parsed=fm)
        else:
            name, desc = _extract_name_desc(fm=fm)
        if name and len(name) < MAX_FRONTMATTER_NAME_LENGTH:
            item.name = name
        if desc:
            item.description = desc
            updated += 1
    logger.info(f"frontmatter: updated description on {updated}/{len(items)} items")
    return items
