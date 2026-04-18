"""MCP_SERVER identifier: rejection gate → tree scanning → keyword fallback.

Three detection paths mirror the plugin/hook identifiers:
  Path A — monorepo tree scanning for package.json / pyproject.toml
  Path B — subpath detection (trusted awesome links)
  Path C — keyword fallback on repo metadata
"""

import re

from agent_tool_hub.config import (
    MCP_MONOREPO_MAX_DEPTH,
    MCP_REJECT_NAME_PREFIXES,
    MCP_REJECT_NAME_SEGMENTS,
    MCP_REJECT_NAME_SUFFIXES,
    MCP_SERVER_KEYWORDS,
    MCP_SERVER_MANIFEST_RE,
    MCP_SIGNAL_KEYWORDS,
    MCP_SKIP_TREE_PREFIXES,
)
from agent_tool_hub.identify.base import RawIdentification
from agent_tool_hub.models import RepoMetadata

_MANIFEST_RE = re.compile(MCP_SERVER_MANIFEST_RE)


def _build_haystack(repo: RepoMetadata) -> str:
    """Combine name, owner, description, and topics into a lowercase search string."""
    return " ".join(
        [
            repo.full_name or "",
            repo.name or "",
            repo.description or "",
            " ".join(repo.topics or []),
        ]
    ).lower()


def _has_strong_server_signal(repo: RepoMetadata) -> bool:
    """Return True when repo is clearly an MCP server repository.

    Two ways to qualify:
    1. Haystack contains an MCP_SERVER_KEYWORDS phrase (e.g. 'mcp-server-x').
    2. Haystack contains both an MCP signal keyword AND 'server'.
    """
    haystack = _build_haystack(repo=repo)
    if any(kw in haystack for kw in MCP_SERVER_KEYWORDS):
        return True
    has_mcp = any(kw in haystack for kw in MCP_SIGNAL_KEYWORDS)
    has_server = "server" in haystack
    return has_mcp and has_server


def _should_reject(repo: RepoMetadata) -> bool:
    """Rejection gate: return True for repos that are clearly NOT MCP servers."""
    name_lower = (repo.name or "").lower()

    for suffix in MCP_REJECT_NAME_SUFFIXES:
        if name_lower.endswith(suffix):
            return True

    for prefix in MCP_REJECT_NAME_PREFIXES:
        if name_lower.startswith(prefix) and "server" not in name_lower:
            return True

    for segment in MCP_REJECT_NAME_SEGMENTS:
        if segment in name_lower and "server" not in name_lower:
            return True

    haystack = _build_haystack(repo=repo)
    if not any(kw in haystack for kw in MCP_SIGNAL_KEYWORDS):
        return True

    return False


def _scan_tree(tree: list[dict], repo: RepoMetadata) -> list[RawIdentification]:
    """Path A: scan tree for monorepo server directories."""
    strong_signal = _has_strong_server_signal(repo=repo)
    found: list[RawIdentification] = []
    seen_dirs: set[str] = set()

    for entry in tree:
        path = entry.get("path", "")
        match = _MANIFEST_RE.match(path)
        if not match:
            continue

        server_dir = match.group("server_dir")
        prefix = match.group("prefix")

        # Skip root-level manifests (no prefix and no parent dir)
        if prefix is None:
            continue

        full_dir = f"{prefix}/{server_dir}"

        # Enforce depth limit
        if full_dir.count("/") + 1 > MCP_MONOREPO_MAX_DEPTH:
            continue

        # Skip excluded directories
        if any(path.startswith(skip) for skip in MCP_SKIP_TREE_PREFIXES):
            continue

        # Directory must contain "mcp" or "server" — unless strong signal
        if not strong_signal:
            dir_lower = full_dir.lower()
            if "mcp" not in dir_lower and "server" not in dir_lower:
                continue

        if full_dir in seen_dirs:
            continue
        seen_dirs.add(full_dir)

        name = server_dir
        desc = repo.description or f"{name} MCP server"
        found.append(
            RawIdentification(path_in_repo=full_dir, name=name, description=desc)
        )

    return found


def _keyword_fallback(repo: RepoMetadata) -> list[RawIdentification]:
    """Path C: accept standalone repos whose metadata mentions MCP server keywords."""
    haystack = _build_haystack(repo=repo)
    if not any(kw in haystack for kw in MCP_SERVER_KEYWORDS):
        return []
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} MCP server"
    return [RawIdentification(path_in_repo=None, name=name, description=desc)]


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None,
) -> list[RawIdentification]:
    """Detect MCP servers via rejection gate, tree scanning, and keyword fallback.

    Path B (subpath) bypasses the rejection gate — awesome links are trusted.
    Path A (tree scan) runs after rejection gate passes.
    Path C (keyword fallback) runs only when A found nothing and subpath is None.
    """
    # Path B: subpath from awesome link — trusted, bypass rejection
    if subpath:
        name = subpath.split("/")[-1] or repo.name or repo.full_name.split("/")[-1]
        desc = repo.description or f"{name} MCP server at {subpath}"
        return [RawIdentification(path_in_repo=subpath, name=name, description=desc)]

    # Rejection gate
    if _should_reject(repo=repo):
        return []

    # Path A: monorepo tree scanning
    tree_items = _scan_tree(tree=tree, repo=repo)
    if tree_items:
        return tree_items

    # Path C: keyword fallback for standalone repos
    return _keyword_fallback(repo=repo)
