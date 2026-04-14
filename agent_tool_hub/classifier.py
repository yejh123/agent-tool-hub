"""Container repo detection."""

from agent_tool_hub.config import (
    CONTAINER_NAME_PATTERNS,
    KNOWN_CONTAINER_REPOS,
)


def is_container_repo(full_name: str) -> bool:
    """Check if a repo is a container (hosts multiple items inside)."""
    if full_name in KNOWN_CONTAINER_REPOS:
        return True
    repo_name = full_name.split("/")[-1].lower()
    return any(pattern in repo_name for pattern in CONTAINER_NAME_PATTERNS)
