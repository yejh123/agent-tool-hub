"""Container repo detection and tree-scan eligibility."""

from agent_tool_hub.config import (
    CONTAINER_NAME_PATTERNS,
    KNOWN_CONTAINER_REPOS,
    TREE_SCAN_KEYWORDS,
)


def is_container_repo(full_name: str) -> bool:
    """Check if a repo is a container (hosts multiple items inside)."""
    if full_name in KNOWN_CONTAINER_REPOS:
        return True
    repo_name = full_name.split("/")[-1].lower()
    return any(pattern in repo_name for pattern in CONTAINER_NAME_PATTERNS)


def should_scan_tree(
    full_name: str, name: str, description: str, topics: list[str]
) -> bool:
    """Check if a repo should have its tree scanned for embedded items."""
    if is_container_repo(full_name):
        return True
    searchable = f"{name} {description} {' '.join(topics)}".lower()
    return any(kw in searchable for kw in TREE_SCAN_KEYWORDS)
