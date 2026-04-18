"""PLUGIN identifier with three detection paths (spec §7.3.5).

Path (A): directory containing ``.claude-plugin/plugin.json``.
Path (B): ``.claude-plugin/marketplace.json`` — expand ``plugins[]``.
Path (C): repo-level fallback when name/topics suggest a plugin and
          neither (A) nor (B) fired.

Path (B) needs the raw marketplace.json content, so the identifier is
called with an optional ``marketplace_contents`` mapping fetched by the
pipeline ahead of time (one extra raw-file fetch per repo that has the
marketplace manifest in its tree).
"""

import json
import re

from agent_tool_hub.config import (
    MARKETPLACE_PATH_RE,
    PLUGIN_KEYWORDS,
    PLUGIN_MANIFEST_PATH_RE,
)
from agent_tool_hub.identify.base import RawIdentification, within_subpath
from agent_tool_hub.models import RepoMetadata
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

_PLUGIN_MANIFEST_RE = re.compile(PLUGIN_MANIFEST_PATH_RE)
_MARKETPLACE_RE = re.compile(MARKETPLACE_PATH_RE)


def find_manifest_directories(tree: list[dict], subpath: str | None) -> list[str | None]:
    """Return directories (``None`` == repo root) containing a plugin manifest."""
    dirs: list[str | None] = []
    seen: set[str | None] = set()
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        match = _PLUGIN_MANIFEST_RE.match(path)
        if not match:
            continue
        parent = match.group(1)  # may be None (repo root)
        if parent in seen:
            continue
        seen.add(parent)
        dirs.append(parent)
    return dirs


def find_marketplace_paths(tree: list[dict], subpath: str | None) -> list[str]:
    """Return full paths of every ``.claude-plugin/marketplace.json`` file."""
    paths: list[str] = []
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        if _MARKETPLACE_RE.match(path):
            paths.append(path)
    return paths


def _expand_marketplace(content: str, repo: RepoMetadata) -> list[RawIdentification]:
    """Parse a marketplace.json and emit one item per local plugin entry.

    External-source entries (``{"source": "github", "repo": x/y}``) are
    skipped with a log warning (spec §7.3.5).
    """
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        logger.warning(f"plugin: marketplace.json in {repo.full_name} is invalid JSON: {exc}")
        return []

    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        return []

    out: list[RawIdentification] = []
    for entry in plugins:
        if not isinstance(entry, dict):
            continue
        source = entry.get("source")
        name = entry.get("name") or ""
        desc = entry.get("description") or repo.description or name
        if isinstance(source, str):
            # Relative local path like "./plugins/foo"
            rel = source.lstrip("./").rstrip("/")
            if not rel:
                continue
            out.append(
                RawIdentification(
                    path_in_repo=rel,
                    name=name or rel.split("/")[-1],
                    description=desc,
                )
            )
        elif isinstance(source, dict):
            src_type = source.get("source") or source.get("type")
            logger.info(
                f"plugin: skipping external marketplace entry in {repo.full_name} "
                f"(name={name!r}, source_type={src_type!r}) — external plugins unsupported in v1"
            )
        else:
            continue
    return out


def _fallback_repo_level(repo: RepoMetadata) -> list[RawIdentification] | None:
    """Path (C): repo-level plugin item when name/topics say 'plugin'."""
    haystack = " ".join([repo.name or "", " ".join(repo.topics or [])]).lower()
    if not any(keyword in haystack for keyword in PLUGIN_KEYWORDS):
        return None
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} plugin"
    return [RawIdentification(path_in_repo=None, name=name, description=desc)]


def identify_with_marketplace(
    tree: list[dict],
    repo: RepoMetadata,
    subpath: str | None,
    marketplace_contents: dict[str, str] | None = None,
) -> list[RawIdentification]:
    """Full three-path plugin identification.

    Path (A) always runs (cheap — tree scan only).
    Path (B) runs only if ``marketplace_contents`` is supplied and the
    tree contains a ``marketplace.json``.
    Path (C) runs only when the subpath is None and paths (A)/(B)
    yielded nothing.
    """
    manifest_dirs = find_manifest_directories(tree=tree, subpath=subpath)
    items: list[RawIdentification] = []
    seen_paths: set[str | None] = set()
    for parent in manifest_dirs:
        key = parent
        if key in seen_paths:
            continue
        seen_paths.add(key)
        name = parent.split("/")[-1] if parent else (repo.name or repo.full_name.split("/")[-1])
        desc = repo.description or f"{name} plugin"
        items.append(RawIdentification(path_in_repo=parent, name=name, description=desc))

    if marketplace_contents:
        for mkt_path in find_marketplace_paths(tree=tree, subpath=subpath):
            content = marketplace_contents.get(mkt_path)
            if not content:
                continue
            for expanded in _expand_marketplace(content=content, repo=repo):
                key = expanded["path_in_repo"]
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                items.append(expanded)

    if items:
        return items
    if subpath is not None:
        return []
    fallback = _fallback_repo_level(repo=repo)
    return fallback or []


def identify(tree: list[dict], repo: RepoMetadata, subpath: str | None) -> list[RawIdentification]:
    """Default identifier entry point — no marketplace expansion.

    The pipeline calls :func:`identify_with_marketplace` directly once
    it has the raw marketplace.json payloads.
    """
    return identify_with_marketplace(
        tree=tree, repo=repo, subpath=subpath, marketplace_contents=None
    )
