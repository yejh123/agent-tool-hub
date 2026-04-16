"""COMMAND identifier: ``commands?/<name>.md`` files."""

import re

from agent_tool_hub.config import COMMAND_PATH_RE, IDENTIFIER_EXCLUDED_NAMES
from agent_tool_hub.identifiers.base import IdentifiedItem, within_subpath
from agent_tool_hub.models import RepoMetadata

_COMMAND_RE = re.compile(COMMAND_PATH_RE, re.IGNORECASE)


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None
) -> list[IdentifiedItem]:
    """Return one item per ``commands?/<name>.md`` file.

    Excludes meta files (README, AGENTS, LICENSE, etc.) by name so we
    don't pick up ``commands/README.md``.
    """
    seen: set[str] = set()
    out: list[IdentifiedItem] = []
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        match = _COMMAND_RE.match(path)
        if not match:
            continue
        name = match.group(1)
        if name.lower() in IDENTIFIER_EXCLUDED_NAMES:
            continue
        if path in seen:
            continue
        seen.add(path)
        desc = repo.description or f"/{name} command from {repo.full_name}"
        out.append(
            IdentifiedItem(path_in_repo=path, name=name, description=desc)
        )
    return out
