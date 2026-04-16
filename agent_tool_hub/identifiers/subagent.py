"""SUBAGENT identifier: ``agents?/<name>.md`` files."""

import re

from agent_tool_hub.config import IDENTIFIER_EXCLUDED_NAMES, SUBAGENT_PATH_RE
from agent_tool_hub.identifiers.base import IdentifiedItem, within_subpath
from agent_tool_hub.models import RepoMetadata

_SUBAGENT_RE = re.compile(SUBAGENT_PATH_RE, re.IGNORECASE)


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None
) -> list[IdentifiedItem]:
    """Return one item per ``agents?/<name>.md`` file.

    Excludes meta files (README, AGENTS, CONTRIBUTING, LICENSE) by name.
    """
    seen: set[str] = set()
    out: list[IdentifiedItem] = []
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        match = _SUBAGENT_RE.match(path)
        if not match:
            continue
        name = match.group(1)
        if name.lower() in IDENTIFIER_EXCLUDED_NAMES:
            continue
        if path in seen:
            continue
        seen.add(path)
        desc = repo.description or f"{name} subagent from {repo.full_name}"
        out.append(
            IdentifiedItem(path_in_repo=path, name=name, description=desc)
        )
    return out
