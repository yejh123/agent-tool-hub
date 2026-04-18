"""HOOK identifier: tree-based path scanning + keyword fallback."""

import re

from agent_tool_hub.config import HOOK_KEYWORDS, HOOK_MANIFEST_RE
from agent_tool_hub.identify.base import RawIdentification, within_subpath
from agent_tool_hub.models import RepoMetadata

_HOOK_RE = re.compile(HOOK_MANIFEST_RE, re.IGNORECASE)


def _scan_tree(tree: list[dict], subpath: str | None) -> list[RawIdentification]:
    """Find hooks/hooks.json files in the tree and emit per-directory items."""
    found: list[RawIdentification] = []
    seen_dirs: set[str] = set()
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        if not _HOOK_RE.match(path):
            continue
        parent_dir = str(path).rsplit("/", maxsplit=1)[0]
        if parent_dir in seen_dirs:
            continue
        seen_dirs.add(parent_dir)
        hook_name = parent_dir.split("/")[-1] if "/" in parent_dir else parent_dir
        found.append(
            RawIdentification(
                path_in_repo=parent_dir,
                name=hook_name,
                description=f"Hook configuration at {parent_dir}",
            )
        )
    return found


def _keyword_fallback(repo: RepoMetadata) -> list[RawIdentification]:
    """Emit a single repo-level item when name/description/topics mention hooks."""
    haystack = " ".join(
        [repo.name or "", repo.description or "", " ".join(repo.topics or [])]
    ).lower()
    if not any(keyword in haystack for keyword in HOOK_KEYWORDS):
        return []
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} hooks repo"
    return [RawIdentification(path_in_repo=None, name=name, description=desc)]


def identify(tree: list[dict], repo: RepoMetadata, subpath: str | None) -> list[RawIdentification]:
    """Detect hooks via tree scanning with keyword fallback.

    1. Scan tree for hooks/hooks.json paths → per-directory items
    2. If tree scan found items, return them (suppresses keyword fallback)
    3. Otherwise, fall back to keyword detection on repo metadata
    4. Keyword fallback only fires when subpath is None (repo-level)
    """
    tree_items = _scan_tree(tree=tree, subpath=subpath)
    if tree_items:
        return tree_items
    if subpath is not None:
        return []
    return _keyword_fallback(repo=repo)
